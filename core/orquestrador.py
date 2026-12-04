"""Orquestrador (camada 4): leva a demanda aprovada de fase em fase pelo dono, e o portão em código decide.

Cada volta (timer de 10 min): pausa, política nas demandas triadas em intake, e, para cada demanda em SPIKE ou
SPEC, uma geração da fase por vez. A geração é uma execução `fase` sob lease: reserva o orçamento, manda o pedido ao
dono pelo relay e, nas voltas seguintes, consulta a entrega. Pronta, o portão da fase julga: passa e a demanda
avança; reprova (ou a vez falha, ou passa de 24 h) e a fase volta ao dono numa geração nova. Na terceira devolução
da mesma fase, BLOCKED. Em DEV, com `HUGGSOS_EXECUTOR_CODIGO=1` e um produtor, chama o executor de código;
desligado, a demanda fica parada e o digest mostra "espera executor".
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from core import evidencias, executor_codigo, pausa, politica, portoes
from core.demand_lifecycle import Demand, DemandLifecycleService, MissingArtefactError, Phase
from core.nucleo import banco, reservas
from core.nucleo.execucoes import Estado, Execucoes
from core.ponte import PonteFalhou
from core.triagem import PROXIMA_FASE

DONO = "Esteira"
ATOR = "orquestrador"
TIPO = "fase"
LIMITE_POR_HORA = 30
MAX_DEVOLUCOES = 3
PRAZO = timedelta(hours=24)
MAX_PEDIDO = 8000  # o MAX_TEXTO do relay
INSTRUCOES = Path(__file__).parents[1] / "agentes" / "esteira" / "instrucoes.md"
_FIM = {"failed", "interrupted", "cancelled"}
# o que o dono pode gravar em cada fase: o resto da resposta (triagem, critério) não toca a demanda
_ARTEFATOS = {"spike": ("achado",), "spec": ("plano", "teste_reproducao")}
_RESPOSTA = {"spike": 'Responda só com um bloco JSON: {"achado": {...}}.',
             "spec": 'Responda só com um bloco JSON: {"plano": {...}}.',
             "spec-correcao_direta": 'Responda só com um bloco JSON: {"plano": {...}, "teste_reproducao": {...}}.'}


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _trilha(d: Demand) -> str:
    triagem = (d.artefacts or {}).get("triagem")
    return str(triagem.get("trilha") or "") if isinstance(triagem, dict) else ""


def primeiro_json(texto: str):
    """O primeiro objeto JSON do texto (dentro ou fora de bloco de código); None se não houver."""
    dec, i = json.JSONDecoder(), (texto or "").find("{")
    while i >= 0:
        try:
            obj, _ = dec.raw_decode(texto, i)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
        i = texto.find("{", i + 1)
    return None


def pedido(d: Demand) -> str:
    """As instruções do dono mais a demanda em JSON; os artefatos anteriores saem se não couber no relay."""
    fase, art = d.phase.value, dict(d.artefacts or {})
    corpo = {"id": d.id, "titulo": d.title, "descricao": (d.description or "")[:1500], "fase": fase,
             "trilha": _trilha(d), "criterio_sucesso": art.get("criterio_sucesso"), "evidencia": art.get("evidencia"),
             "artefatos_anteriores": {k: v for k, v in art.items() if k not in ("criterio_sucesso", "evidencia")}}
    pede = _RESPOSTA.get(f"{fase}-{_trilha(d)}", _RESPOSTA[fase])
    instrucoes = INSTRUCOES.read_text(encoding="utf-8").strip()

    def montar() -> str:
        return f"{instrucoes}\n\n## Demanda\n\n```json\n{json.dumps(corpo, ensure_ascii=False, indent=1)}\n```\n\n{pede}"
    texto = montar()
    if len(texto) > MAX_PEDIDO:
        corpo["artefatos_anteriores"] = {"cortados": sorted(corpo["artefatos_anteriores"])}
        texto = montar()
    return texto[:MAX_PEDIDO]


def _ler(db_path: Path, sql: str, args: tuple = ()) -> list:
    c = banco.conectar(db_path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _gravar(db_path: Path, sql: str, args: tuple) -> None:
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute(sql, args)
    finally:
        c.close()


def _da_fase(db_path: Path, demanda: str, fase: str, estados: tuple[str, ...]) -> list:
    return _ler(db_path, f"SELECT id, checkpoint FROM execucoes WHERE tipo = ? AND demanda = ?"
                         f" AND json_extract(checkpoint, '$.fase') = ? AND estado IN ({', '.join('?' * len(estados))})"
                         " ORDER BY id", (TIPO, demanda, fase, *estados))


def _esperar(db_path: Path, demanda: str, motivo: str, agora: datetime) -> str:
    _gravar(db_path, "INSERT INTO orquestrador_espera (demanda, motivo, quando) VALUES (?, ?, ?) ON CONFLICT(demanda)"
                     " DO UPDATE SET motivo = excluded.motivo, quando = excluded.quando", (demanda, motivo, _iso(agora)))
    return motivo


def esperando(db_path: Path) -> list[tuple[str, str]]:
    """(demanda, motivo) das demandas em SPIKE ou SPEC que o orquestrador não mandou ao dono (o digest lê daqui)."""
    return [tuple(r) for r in _ler(db_path, "SELECT e.demanda, e.motivo FROM orquestrador_espera e JOIN demands d"
                                            " ON d.id = e.demanda WHERE d.phase IN ('spike', 'spec') ORDER BY e.demanda")]


def _parecer(d: Demand, resposta) -> portoes.Parecer:
    # com o checkout do repositório, o portão confere cada caminho:linha citado (o mesmo HUGGSOS_REPO do executor)
    raiz = Path(os.environ["HUGGSOS_REPO"]) if os.environ.get("HUGGSOS_REPO", "").strip() else None
    if d.phase == Phase.SPIKE:
        parecer = portoes.portao_spike(resposta or {}, d.artefacts or {}, raiz)
    else:
        parecer = portoes.portao_spec(resposta or {}, d.artefacts or {}, _trilha(d), raiz)
    return portoes.com_evidencia(parecer, resposta)


class _Volta:
    def __init__(self, svc, db_path, relay, agora, ligado, disponivel_usd, estimativa_usd):
        self.svc, self.db, self.relay, self.agora = svc, Path(db_path), relay, agora
        self.ligado, self.disponivel, self.estimativa = ligado, disponivel_usd, estimativa_usd
        self.ex, self.lease = Execucoes(db_path), f"{ATOR}-{uuid.uuid4().hex[:12]}"

    def tratar(self, d: Demand) -> str | None:
        fase = d.phase.value
        aberta = next(iter(_da_fase(self.db, d.id, fase, ("triada", "em_execucao"))), None)
        if aberta is None or "entrega" not in json.loads(aberta[1]):
            if not self.ligado:
                return _esperar(self.db, d.id, "dono desligado", self.agora)
            envios = _ler(self.db, "SELECT COUNT(*) FROM envios_dono WHERE agente = ? AND quando > ?",
                          (DONO, _iso(self.agora - timedelta(hours=1))))[0][0]
            if envios >= LIMITE_POR_HORA:
                return "limite por hora"
        if aberta is None:
            geracao = len(_da_fase(self.db, d.id, fase, tuple(e.value for e in Estado))) + 1
            id = self.ex.criar(TIPO, self.agora, demanda=d.id, quem=ATOR, checkpoint={"fase": fase, "geracao": geracao})
        else:
            id = aberta[0]
        tomada = self.ex.tomar(self.lease, self.agora, id=id)
        if tomada is None:
            return None  # outra volta está com ela
        try:
            if "entrega" not in tomada.checkpoint:
                return self.enviar(d, tomada)
            return self.consultar(d, tomada)
        finally:
            self.ex.soltar(id, self.lease)

    def enviar(self, d: Demand, ex) -> str:
        cp = ex.checkpoint
        chave = f"fase:{d.id}:{cp['fase']}:{cp['geracao']}"

        def reservar(c):
            if reservas.status(c, chave) is None:
                reservas.reservar(c, chave, self.estimativa, self.disponivel, self.agora, execucao_id=ex.id)
        try:
            self.ex.salvar(ex.id, self.lease, cp, self.agora, efeitos=reservar)
        except reservas.OrcamentoInsuficiente:
            return _esperar(self.db, d.id, "sem orçamento", self.agora)
        try:
            # o id repete na nova tentativa: o OpenBot o usa como chave e não enfileira duas vezes
            entrega = self.relay.enviar(pedido(d), f"fase-{d.id}-{cp['fase']}-{cp['geracao']}", agente=DONO)
        except PonteFalhou:
            return "relay fora"

        def anotar(c):
            c.execute("INSERT INTO envios_dono (agente, quando) VALUES (?, ?)", (DONO, _iso(self.agora)))
            c.execute("DELETE FROM orquestrador_espera WHERE demanda = ?", (d.id,))
        self.ex.salvar(ex.id, self.lease, {**cp, "entrega": entrega, "enviada_em": _iso(self.agora), "chave": chave},
                       self.agora, efeitos=anotar)
        return "enviada"

    def consultar(self, d: Demand, ex) -> str | None:
        cp, fase = ex.checkpoint, d.phase.value
        try:
            estado = self.relay.consultar(cp["entrega"], agente=DONO)
        except PonteFalhou:
            return None  # relay fora agora: a entrega segue aberta
        status, resposta = estado.get("status"), None
        if status == "completed":
            resposta = primeiro_json(estado.get("resposta") or "")
            parecer = _parecer(d, resposta)
        elif status in _FIM:
            parecer = portoes.Parecer(False, [f"a vez do agente terminou como {status}"])
        elif self.agora - datetime.fromisoformat(cp["enviada_em"]) > PRAZO:
            espera = " (o agente espera alguém no OpenBot)" if estado.get("espera_pessoa") else ""
            parecer = portoes.Parecer(False, [f"passou de 24 h sem resposta{espera}"])
        else:
            return None
        proxima = Phase(PROXIMA_FASE[fase])
        if parecer.passa:
            anteriores = dict(d.artefacts or {})
            gravados = [k for k in _ARTEFATOS[fase] if k in resposta]
            for k in gravados:
                self.svc.update_artefact(d.id, k, resposta[k])
            try:
                self.svc.transition(d.id, proxima, actor=ATOR, reason=f"portão de {fase} passou")
            except MissingArtefactError as exc:
                for k in gravados:  # desfaz: a fase volta ao dono como devolução
                    self.svc.update_artefact(d.id, k, anteriores.get(k))
                parecer = portoes.Parecer(False, [f"portão {fase}->{proxima.value}: {exc.detail or ', '.join(exc.missing)}"])
        evidencias.gravar(self.db, d.id, fase, DONO, parecer,
                          {"artefato": resposta, "status": status, "geracao": cp["geracao"]}, self.agora)

        def fechar(c):
            if reservas.status(c, cp["chave"]) == "reservada":
                reservas.liquidar(c, cp["chave"], 0.0, self.agora)  # o OpenBot é assinatura: a vez não custa
        motivo = "; ".join(parecer.motivos)
        self.ex.mudar(ex.id, Estado.CONCLUIDA if parecer.passa else Estado.FALHOU, ATOR, self.agora,
                      motivo=motivo[:500], dono=self.lease, efeitos=fechar)
        if parecer.passa:
            return proxima.value
        if len(_da_fase(self.db, d.id, fase, (Estado.FALHOU.value,))) >= MAX_DEVOLUCOES:
            self.svc.block_demand(d.id, waiting_on=f"{MAX_DEVOLUCOES} devoluções no portão de {fase}: {motivo}"[:300],
                                  next_action="mantenedor revê a demanda", actor=ATOR, reason=motivo[:1000])
            return Phase.BLOCKED.value
        return "devolvida"


def config_executor() -> dict | None:
    """repo, base e comando da suíte do ambiente; None se faltar algo ou o comando não for lista JSON de textos."""
    repo, base = os.environ.get("HUGGSOS_REPO", "").strip(), os.environ.get("HUGGSOS_BASE", "").strip() or "main"
    try:
        testes = json.loads(os.environ.get("HUGGSOS_TESTES", ""))
    except ValueError:
        return None
    if not repo or not isinstance(testes, list) or not testes or not all(isinstance(t, str) for t in testes):
        return None
    return {"repo": Path(repo), "base": base, "comando_testes": testes}


def _dev(svc, db_path: Path, agora: datetime, produtor) -> dict[str, str]:
    """Cada demanda em DEV numa vez do executor; o nome da fase nova, "devolvida" ou o que falta para rodar."""
    mudou: dict[str, str] = {}
    cfg = config_executor()
    for d in sorted(svc.list_demands(Phase.DEV, limit=1000), key=lambda d: (d.created_at, d.id)):
        if produtor is None:
            mudou[d.id] = "executor sem produtor (Fase 0)"
        elif cfg is None:
            mudou[d.id] = "executor sem configuração"
        else:
            parecer = executor_codigo.executar(svc, db_path, d.id, agora, produtor=produtor, **cfg)
            fase = svc.get_demand(d.id).phase
            if parecer.motivos == [executor_codigo.OCUPADO]:
                mudou[d.id] = "executor ocupado"
            else:
                mudou[d.id] = "devolvida" if fase == Phase.DEV else fase.value
    return mudou


def volta(svc: DemandLifecycleService, db_path: Path, relay, agora: datetime, *, donos, disponivel_usd: float,
          estimativa_usd: float, produtor=None) -> dict[str, str]:
    """Uma volta; devolve {demanda: estado} do que mudou ou espera (dono desligado, limite, orçamento)."""
    if pausa.pausado(db_path):
        return {}
    mudou: dict[str, str] = {}
    for d in svc.list_demands(Phase.INTAKE, limit=1000):
        if (d.artefacts or {}).get("triagem"):
            decisao = politica.aplicar(svc, db_path, d.id, agora, disponivel_usd=disponivel_usd,
                                       estimativa_usd=estimativa_usd)
            if decisao.aprova:
                mudou[d.id] = Phase.SPIKE.value
    if executor_codigo.ligado():  # DEV antes de SPEC: a demanda que chega a DEV só roda na próxima volta
        mudou.update(_dev(svc, db_path, agora, produtor))
    ligado = any(str(n).strip().lower() == DONO.lower() for n in donos)
    v = _Volta(svc, db_path, relay, agora, ligado, disponivel_usd, estimativa_usd)
    # SPEC antes de SPIKE: a demanda que passa da SPIKE só é mandada na próxima volta (uma mudança por volta)
    for fase in (Phase.SPEC, Phase.SPIKE):
        for d in sorted(svc.list_demands(fase, limit=1000), key=lambda d: (d.created_at, d.id)):  # a mais antiga antes
            estado = v.tratar(d)
            if estado:
                mudou[d.id] = estado
    return mudou
