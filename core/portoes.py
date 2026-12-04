"""Portões em código por fase (camada 4): decidem se o trabalho do dono passa. O modelo nunca julga.

Puro, sem banco. Cada regra que falha vira um motivo; sem motivo, passa. `com_evidencia` fecha a porta ao PASS
sem evidência: quem grava o parecer passa por ela.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from core.security.dlp_guardrail import _API_KEY_PATTERN

_CAMPOS_CRITERIO = ("metrica", "linha_base", "alvo")
_FALHA = re.compile(r"\b(fail(ed|ures?)?|errors?|falh(ou|a|aram))\b", re.IGNORECASE)
_SUCESSO = re.compile(r"\b(passed|ok|sucesso)\b", re.IGNORECASE)
# chaves de provedor do DLP do projeto, e o que ele não cobre: chave privada, token de bot, senha atribuída
_SEGREDOS = (
    _API_KEY_PATTERN,
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    re.compile(r"(?i)\b(password|passwd|senha|secret|token|api_key)\s*[:=]\s*['\"][^'\"\s]{6,}['\"]"),
)


@dataclass
class Parecer:
    passa: bool
    motivos: list[str] = field(default_factory=list)


def _parecer(motivos: list[str]) -> Parecer:
    return Parecer(not motivos, motivos)


def _texto(valor) -> str:
    if isinstance(valor, str):
        return valor.strip()
    return "" if not valor else json.dumps(valor, ensure_ascii=False)


def _criterio(dele, da_demanda) -> list[str]:
    """O critério de sucesso volta sem mudança: mesma métrica, mesma linha de base, mesmo alvo."""
    if not isinstance(dele, dict) or not isinstance(da_demanda, dict) or any(
            _texto(dele.get(k)) != _texto(da_demanda.get(k)) for k in _CAMPOS_CRITERIO):
        return ["criterio_sucesso diferente do da demanda (metrica, linha_base e alvo)"]
    return []


def _caminho_relativo(c) -> bool:
    if not isinstance(c, str) or not c.strip():
        return False
    p = PurePosixPath(c.strip().replace("\\", "/"))
    return not p.is_absolute() and ".." not in p.parts and not re.match(r"^[A-Za-z]:", c.strip())


_URL = re.compile(r"\bhttps?://\S+")
_CITACAO = re.compile(r"(?<![\w/.:-])((?:\.\./|[\w.-]+/)*[\w-][\w.-]*\.\w+):(\d+)(?:-(\d+))?\b")


def citacoes(texto: str, raiz: Path) -> tuple[int, list[str]]:
    """(citações `caminho:linha` conferíveis, motivos das que não batem com o repositório em *raiz*)."""
    raiz, contadas, motivos = Path(raiz).resolve(), 0, []
    for m in _CITACAO.finditer(_URL.sub(" ", texto)):
        caminho, ate = m.group(1), int(m.group(3) or m.group(2))
        alvo = (raiz / caminho).resolve()
        if "/" not in caminho and not alvo.is_file():
            continue  # sem barra e sem arquivo (um endereço com porta, por exemplo): não é citação
        contadas += 1
        if not alvo.is_relative_to(raiz):
            motivos.append(f"cita {m.group(0)}, fora da raiz do repositório")
        elif not alvo.is_file():
            motivos.append(f"cita {m.group(0)}, mas o arquivo não existe")
        else:
            linhas = len(alvo.read_text(encoding="utf-8", errors="replace").splitlines())
            if ate > linhas:
                motivos.append(f"cita {m.group(0)}, mas o arquivo tem {linhas} linhas")
    return contadas, motivos


def portao_spike(artefato, demanda_artefatos: dict, raiz: Path | None = None) -> Parecer:
    """*artefato* é a resposta do dono: `{"achado": {...}}`. Com *raiz*, as citações `caminho:linha` são conferidas
    e a evidência precisa de pelo menos uma."""
    achado = artefato.get("achado") if isinstance(artefato, dict) else None
    if not isinstance(achado, dict):
        return _parecer(["achado ausente ou não é um objeto"])
    motivos = [f"achado sem {k}" for k in ("resumo", "causa", "evidencia") if not _texto(achado.get(k))]
    proposta = _texto((demanda_artefatos or {}).get("evidencia"))
    if proposta and _texto(achado.get("evidencia")) and proposta not in _texto(achado.get("evidencia")):
        motivos.append("a evidencia do achado não cita a evidência da proposta")
    if raiz is not None:
        contadas, falsas = citacoes(" ".join(_texto(achado.get(k)) for k in ("resumo", "causa", "evidencia")), raiz)
        motivos += falsas
        if not citacoes(_texto(achado.get("evidencia")), raiz)[0]:
            motivos.append("a evidencia do achado não traz nenhum caminho:linha do repositório")
    return _parecer(motivos + _criterio(achado.get("criterio_sucesso"), (demanda_artefatos or {}).get("criterio_sucesso")))


def portao_spec(artefato, demanda_artefatos: dict, trilha: str, raiz: Path | None = None) -> Parecer:
    """*artefato* é a resposta do dono: `{"plano": {...}}`, e `teste_reproducao` na correção direta."""
    plano = artefato.get("plano") if isinstance(artefato, dict) else None
    if not isinstance(plano, dict):
        return _parecer(["plano ausente ou não é um objeto"])
    motivos = []
    caminhos = plano.get("caminhos")
    if not isinstance(caminhos, list) or not caminhos or not all(_caminho_relativo(c) for c in caminhos):
        motivos.append("plano.caminhos precisa ser uma lista não vazia de caminhos relativos, sem ..")
    if not isinstance(plano.get("passos"), list) or not plano["passos"]:
        motivos.append("plano.passos precisa ser uma lista não vazia")
    motivos += _criterio(plano.get("criterio_sucesso"), (demanda_artefatos or {}).get("criterio_sucesso"))
    if trilha == "correcao_direta":
        teste = artefato.get("teste_reproducao")
        if not isinstance(teste, dict) or not _texto(teste.get("teste")) or not _texto(teste.get("comando")):
            motivos.append("correcao_direta exige teste_reproducao com teste e comando")
    if raiz is not None:  # caminhos pode ter arquivo novo: só a citação com linha é conferida
        motivos += citacoes(_texto(plano), raiz)[1]
    return _parecer(motivos)


def _sob(arquivo: str, caminhos: list) -> bool:
    a = arquivo.replace("\\", "/").strip()
    return any(a == c or a.startswith(c + "/") for c in (str(x).replace("\\", "/").strip().rstrip("/") for x in caminhos))


def portao_dev(evidencia, plano, diff_arquivos: list[str], diff_texto: str) -> Parecer:
    """O teste novo falha na base e passa na branch, a suíte está verde e o diff fica nos caminhos do plano."""
    ev = evidencia if isinstance(evidencia, dict) else {}
    motivos = []
    if not isinstance(ev.get("comandos"), list) or not ev["comandos"]:
        motivos.append("evidencia sem comandos")
    if not _FALHA.search(_texto(ev.get("antes"))):
        motivos.append("evidencia.antes não mostra o teste novo falhando na base")
    depois = _texto(ev.get("depois"))
    if not _SUCESSO.search(depois) or _FALHA.search(depois):
        motivos.append("evidencia.depois não mostra o teste passando na branch")
    if ev.get("suite_verde") is not True:
        motivos.append("suite_verde não é True")
    if not _texto(ev.get("metrica")):
        motivos.append("evidencia sem metrica")
    caminhos = (plano or {}).get("caminhos") if isinstance(plano, dict) else None
    fora = [a for a in diff_arquivos or [] if not _sob(a, caminhos or [])]
    if fora:
        motivos.append("diff fora dos caminhos do plano: " + ", ".join(fora[:10]))
    if any(p.search(diff_texto or "") for p in _SEGREDOS):
        motivos.append("diff tem algo com cara de segredo")  # sem repetir o trecho no motivo
    return _parecer(motivos)


def com_evidencia(parecer: Parecer, evidencia) -> Parecer:
    """Um PASS sem evidência vira reprovação."""
    if parecer.passa and not evidencia:
        return Parecer(False, ["PASS sem evidência"])
    return parecer
