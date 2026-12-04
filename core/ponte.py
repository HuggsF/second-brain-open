"""Ponte Telegram → OpenBot: o que o mantenedor escreve ao bot vai ao agente do OpenBot, e a resposta volta.

Cada mensagem passa por duas fases, sem bloquear: `enviar` põe a mensagem na fila do agente (uma vez; a chave de
repetição do OpenBot é tg-<chat>-<mensagem>) e guarda a entrega; `consultar`, a cada volta, lê a entrega até ela
terminar. A resposta sai sem pedido de ok (pedido do mantenedor, 2026-12-03), pela outbox, uma vez, em resposta à
mensagem dele, e só quando faz sentido: vazia, eco da mensagem ou do pedido, ou igual à última resposta enviada não
sai. Falha e prazo vencido viram um aviso curto. O OpenBot roda como `openbot`; a ponte só fala com o relay
(`scripts/openbot_relay.py`) por um socket Unix, sem ver o token dele. Mensagem que começa com `@prefixo` vai ao
agente do mapa de HUGGSOS_ROTAS; sem prefixo, ao agente padrão do relay.
"""
from __future__ import annotations

import json
import os
import re
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import coletores, evidencias, pausa, pulsos
from core.briefing import EFEITO_TEXTO
from core.nucleo import banco, outbox

MAX_RESPOSTA = 3500
MAX_TENTATIVAS = 3
PRAZO = timedelta(hours=24)  # entrega que não termina nisso (agente esperando alguém, por exemplo) expira
ESPERA_RELAY_S = 60
# long polling do Telegram: longo quando nada espera o agente (mensagem nova chega na hora mesmo assim);
# curto quando há resposta pendente, para a ponte conferir a entrega logo e não 25 s depois
ESPERA_LONGA_S = 25
ESPERA_CURTA_S = 2
JANELA_PORTAO = timedelta(days=30)
_INICIO = "ponte-inicio"
_TABELA = ("CREATE TABLE IF NOT EXISTS ponte (id_externo TEXT PRIMARY KEY, estado TEXT NOT NULL,"
           " tentativas INTEGER NOT NULL DEFAULT 0, entrega TEXT, resposta TEXT, seq INTEGER,"
           " criada TEXT NOT NULL, atualizada TEXT NOT NULL, agente TEXT)")
PEDIDO = ("Mensagem do Hugo pelo Telegram. Responda em português, curto, como resposta de chat; a sua resposta "
          "volta para o Telegram dele.\n\n{texto}")
_CABECA = "mensagem do hugo pelo telegram"
_PREFIXO = re.compile(r"^@([a-z0-9_-]{1,30})\b\s*", re.IGNORECASE)
_FIM = {"failed", "interrupted", "cancelled"}


class PonteFalhou(Exception):
    """O relay não atendeu agora; a mensagem fica como está e é tentada na próxima volta."""


def _normal(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def _preparar(c) -> None:
    with c:
        c.execute(_TABELA)
        if "agente" not in {r[1] for r in c.execute("PRAGMA table_info(ponte)")}:  # banco de antes do roteamento
            c.execute("ALTER TABLE ponte ADD COLUMN agente TEXT")


def rotas(caminho: str | None) -> dict[str, str]:
    """{prefixo: nome do agente} do arquivo de HUGGSOS_ROTAS (uma linha `prefixo=Nome` por rota); sem arquivo, vazio."""
    try:
        linhas = Path(caminho).read_text(encoding="utf-8").splitlines() if caminho else []
    except OSError:
        return {}
    mapa = {}
    for linha in linhas:
        prefixo, igual, nome = linha.strip().partition("=")
        prefixo = prefixo.strip().lower().removeprefix("@")
        if igual and prefixo and nome.strip() and not prefixo.startswith("#"):
            mapa[prefixo] = nome.strip()
    return mapa


def _rotear(texto: str, mapa: dict[str, str]) -> tuple[str | None, str, str | None]:
    """(agente, texto para ele, prefixo desconhecido): sem prefixo, o agente é o padrão (None)."""
    achado = _PREFIXO.match(texto.lstrip())
    if not achado:
        return None, texto, None
    prefixo = achado.group(1).lower()
    if prefixo not in mapa:
        return None, texto, prefixo
    return mapa[prefixo], texto.lstrip()[achado.end():], None


def _desconhecido(prefixo: str, mapa: dict[str, str]) -> str:
    lista = f"Agentes: {', '.join('@' + p for p in sorted(mapa))}." if mapa else "Nenhum agente além do padrão."
    return f"Não conheço @{prefixo}. {lista}"


def linha_do_portao(db_path: Path, agora: datetime) -> str:
    """'Portão (30 dias): Esteira 4/5.' com a taxa de cada dono; vazio sem pareceres na janela."""
    taxa = evidencias.taxa_por_dono(db_path, agora - JANELA_PORTAO)
    partes = [f"{dono} {p}/{t}" + (" (pronto para o próximo dono)" if evidencias.pronto_para_proximo(p, t) else "")
              for dono, (p, t) in sorted(taxa.items())]
    return f"Portão (30 dias): {', '.join(partes)}." if partes else ""


def espera_do_telegram(db_path: Path) -> int:
    """Segundos de long polling da próxima volta: curto enquanto alguma resposta do agente está pendente."""
    c = banco.conectar(db_path)
    try:
        _preparar(c)
        aberta = c.execute("SELECT 1 FROM ponte WHERE estado = 'aguardando' LIMIT 1").fetchone()
    finally:
        c.close()
    return ESPERA_CURTA_S if aberta else ESPERA_LONGA_S


def iniciar(db_path: Path, agora: datetime) -> None:
    """Marca desde quando a ponte responde: o que foi coletado antes não vira pergunta ao agente."""
    coletores.preparar(db_path)
    c = banco.conectar(db_path)
    try:
        _preparar(c)
        with c:
            c.execute("INSERT OR IGNORE INTO posicoes (consumidor, evento_id) VALUES (?, ?)",
                      (_INICIO, int(agora.timestamp())))
    finally:
        c.close()


def _gravar(c, id_externo: str, agora: datetime, **campos) -> None:
    c.execute("INSERT OR IGNORE INTO ponte (id_externo, estado, criada, atualizada) VALUES (?, 'nova', ?, ?)",
              (id_externo, agora.isoformat(), agora.isoformat()))
    sets = ", ".join(f"{k} = ?" for k in campos)
    c.execute(f"UPDATE ponte SET {sets}, atualizada = ? WHERE id_externo = ?",
              (*campos.values(), agora.isoformat(), id_externo))


def _avisar_falha(c, id_externo: str, motivo: str, agora: datetime) -> None:
    mid = id_externo.partition(":")[2]
    outbox.enfileirar(c, EFEITO_TEXTO, f"ponte-falha:{id_externo}", "no_maximo_uma",
                      {"texto": f"Não consegui a resposta do OpenBot para esta mensagem ({motivo}).",
                       "responder_a": int(mid) if mid.isdigit() else None}, agora)


def _decidir(c, db_path: Path, id_externo: str, texto: str, resposta: str, agora: datetime,
             agente: str | None = None) -> str:
    """Valida e, se fizer sentido, põe a resposta na outbox; tudo numa transação com o estado."""
    resposta = (resposta or "").strip()[:MAX_RESPOSTA]
    with c:
        espera = pulsos.comecar(c)
        # a "mensagem anterior" é a última resposta do mesmo agente posta na fila que não falhou, na ordem em que
        # foram postas; o agente padrão conta como vazio
        anterior = c.execute(
            "SELECT p.resposta FROM ponte p LEFT JOIN outbox o ON o.chave = 'ponte:' || p.id_externo"
            " WHERE p.estado = 'enviada' AND COALESCE(o.status, '') != 'falhou' AND COALESCE(p.agente, '') = ?"
            " ORDER BY p.seq DESC LIMIT 1", (agente or "",)).fetchone()
        r = _normal(resposta)
        if not r:
            estado = "vazia"
        elif r in (_normal(texto), _normal(anterior[0] if anterior else "")) or _CABECA in r:
            estado = "repetida"  # eco da mensagem ou do pedido, ou a mesma resposta de antes: não sai de novo
        else:
            estado = "enviada"
            mid = id_externo.partition(":")[2]
            outbox.enfileirar(c, EFEITO_TEXTO, f"ponte:{id_externo}", "no_maximo_uma",
                              {"texto": resposta, "responder_a": int(mid) if mid.isdigit() else None}, agora)
        seq = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM ponte").fetchone()[0] if estado == "enviada" else None
        _gravar(c, id_externo, agora, estado=estado, resposta=resposta, seq=seq)
    pulsos.anotar_espera(db_path, "ponte", agora, espera)
    return estado


def _aplicar_comando(c, db_path: Path, comando: str, agora: datetime) -> str:
    """Na transação de quem chama: muda o interruptor e devolve a resposta ao mantenedor."""
    if comando == "/pausar":
        return "Pausado. Nada novo roda até /retomar." if pausa.pausar_em(c, "telegram", agora) else "Já estava pausado."
    if comando == "/retomar":
        return "Retomado." if pausa.retomar_em(c, "telegram", agora) else "Não estava pausado."
    linha = c.execute("SELECT ligado, quando, quem FROM interruptores WHERE nome = ?", (pausa.NOME,)).fetchone()
    estado = f"Pausado desde {linha[1]} por {linha[2]}." if linha and linha[0] else "Rodando."
    return "\n".join(filter(None, (estado, pulsos.linha_de_estado(c, agora), linha_do_portao(db_path, agora))))


def processar(db_path: Path, relay, agora: datetime) -> dict[str, str]:
    """Uma volta: manda as mensagens novas e consulta as entregas abertas; devolve {id_externo: estado} do que mudou."""
    c = banco.conectar(db_path)
    try:
        _preparar(c)
        inicio = c.execute("SELECT evento_id FROM posicoes WHERE consumidor = ?", (_INICIO,)).fetchone()
        if not inicio:
            return {}
        desde = coletores._iso(datetime.fromtimestamp(inicio[0], timezone.utc))
        linhas = c.execute(
            "SELECT k.id_externo, k.texto, p.estado, p.tentativas, p.entrega, p.criada, p.agente FROM coletas k"
            " LEFT JOIN ponte p ON p.id_externo = k.id_externo WHERE k.fonte = 'telegram' AND k.quando >= ?"
            " AND (p.estado IS NULL OR p.estado IN ('nova', 'pendente', 'aguardando')) ORDER BY k.quando, k.id",
            (desde,)).fetchall()
        mudou = {}
        mapa = rotas(os.environ.get("HUGGSOS_ROTAS"))  # relido a cada volta: o arquivo é pequeno
        for id_externo, texto, estado, tentativas, entrega, criada, agente in linhas:
            chat, _, mid = id_externo.partition(":")
            desconhecido = None
            if estado != "aguardando":
                agente, pedido, desconhecido = _rotear(texto, mapa)
            if estado is None and (pausa.comando(texto) or desconhecido):
                with c:
                    espera = pulsos.comecar(c)
                    resposta = (_aplicar_comando(c, db_path, pausa.comando(texto), agora) if pausa.comando(texto)
                                else _desconhecido(desconhecido, mapa))
                    outbox.enfileirar(c, EFEITO_TEXTO, f"ponte:{id_externo}", "no_maximo_uma",
                                      {"texto": resposta, "responder_a": int(mid) if mid.isdigit() else None}, agora)
                    _gravar(c, id_externo, agora, estado="comando", resposta=resposta)
                pulsos.anotar_espera(db_path, "ponte", agora, espera)
                mudou[id_externo] = "comando"
                continue
            if estado != "aguardando":
                try:
                    entrega = relay.enviar(PEDIDO.format(texto=pedido), f"tg-{chat}-{mid}", agente=agente)
                except PonteFalhou as exc:
                    with c:
                        n = (tentativas or 0) + 1
                        _gravar(c, id_externo, agora, estado="falhou" if n >= MAX_TENTATIVAS else "pendente",
                                tentativas=n)
                        if n >= MAX_TENTATIVAS:
                            _avisar_falha(c, id_externo, str(exc)[:120], agora)
                    mudou[id_externo] = "falhou" if n >= MAX_TENTATIVAS else "pendente"
                    continue
                with c:
                    _gravar(c, id_externo, agora, estado="aguardando", entrega=entrega, agente=agente)
                mudou[id_externo] = "aguardando"
                criada = criada or agora.isoformat()
            try:
                estado_entrega = relay.consultar(entrega, agente=agente)
            except PonteFalhou:
                continue  # relay ou OpenBot fora agora: a entrega segue aberta e é lida na próxima volta
            status = estado_entrega.get("status")
            if status == "completed":
                mudou[id_externo] = _decidir(c, db_path, id_externo, texto, estado_entrega.get("resposta") or "", agora,
                                            agente)
            elif status in _FIM:
                with c:
                    _gravar(c, id_externo, agora, estado="falhou")
                    _avisar_falha(c, id_externo, f"a vez do agente terminou como {status}", agora)
                mudou[id_externo] = "falhou"
            elif agora - datetime.fromisoformat(criada) > PRAZO:
                motivo = "o agente espera alguém no OpenBot" if estado_entrega.get("espera_pessoa") else "passou de 24h"
                with c:
                    _gravar(c, id_externo, agora, estado="expirada")
                    _avisar_falha(c, id_externo, motivo, agora)
                mudou[id_externo] = "expirada"
        return mudou
    finally:
        c.close()


class RelaySocket:
    """Cliente do relay: uma linha JSON vai, uma linha JSON volta, por conexão."""

    def __init__(self, caminho: str, espera_s: int = ESPERA_RELAY_S):
        self.caminho, self.espera_s = caminho, espera_s

    def _pedir(self, corpo: dict) -> dict:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(self.espera_s)
                s.connect(self.caminho)
                s.sendall(json.dumps(corpo, ensure_ascii=False).encode("utf-8") + b"\n")
                dados = b""
                while not dados.endswith(b"\n") and len(dados) < 1_000_000:
                    parte = s.recv(65536)
                    if not parte:
                        break
                    dados += parte
        except (OSError, AttributeError) as exc:  # AttributeError: plataforma sem AF_UNIX
            raise PonteFalhou(f"relay do OpenBot fora de alcance ({type(exc).__name__})") from None
        try:
            resposta = json.loads(dados)
        except ValueError:
            raise PonteFalhou("o relay respondeu algo que não é JSON") from None
        if not isinstance(resposta, dict) or resposta.get("ok") is not True:
            erro = resposta.get("erro") if isinstance(resposta, dict) else None
            raise PonteFalhou(str(erro or "o relay recusou")[:200])
        return resposta

    def enviar(self, texto: str, id: str, agente: str | None = None) -> str:
        corpo = {"op": "enviar", "texto": texto, "id": id, **({"agente": agente} if agente else {})}
        entrega = self._pedir(corpo).get("entrega")
        if not isinstance(entrega, str) or not entrega:
            raise PonteFalhou("o relay não devolveu a entrega")
        return entrega

    def consultar(self, entrega: str, agente: str | None = None) -> dict:
        return self._pedir({"op": "consultar", "entrega": entrega, **({"agente": agente} if agente else {})})
