import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api/cliente.ts";
import { Nota } from "./Nota.jsx";
import { NOMES_FASE, NOMES_SITUACAO, TRILHAS, barraDeFases, itensDoPasso, montarQuadro, rotuloDias, textoDaRecusa } from "./quadro.ts";

const SELO = { green: "em dia", yellow: "parada há alguns dias", red: "parada há muito tempo" };
const ACOES = {
  bloquear: { rotulo: "Bloquear", carimbo: "Bloqueada" },
  desbloquear: { rotulo: "Desbloquear", carimbo: "Desbloqueada" },
  cancelar: { rotulo: "Cancelar demanda", carimbo: "Cancelada" },
};

function Situacao({ valor }) {
  return <span className={`situacao s-${(valor || "").replace(" ", "-")}`}>{NOMES_SITUACAO[valor] || valor}</span>;
}

function Barra({ fases }) {
  const { total, segmentos } = barraDeFases(fases);
  if (!total) return <span className="barra-vazia">sem demandas</span>;
  const resumo = segmentos.map((s) => `${s.quantidade} em ${s.nome}`).join(", ");
  return (
    <span className="barra" role="img" aria-label={resumo} title={resumo}>
      {segmentos.map((s) => (
        <span key={s.fase} className={`seg f-${s.fase}`} style={{ flexGrow: s.quantidade }} />
      ))}
    </span>
  );
}

function Cartao({ cartao, aberto, movido, aoAbrir }) {
  return (
    <li>
      <button
        className={`cartao${aberto ? " aberto" : ""}${movido ? " movido" : ""}`}
        onClick={() => aoAbrir(cartao.id)}
        aria-expanded={aberto}
      >
        <span className="cartao-id">{cartao.id}</span>
        <span className="cartao-titulo">{cartao.titulo}</span>
        <span className="cartao-meta">
          <span className={`selo selo-${cartao.selo}`} aria-label={SELO[cartao.selo]} title={SELO[cartao.selo]} />
          {rotuloDias(cartao.dias)}
        </span>
        {cartao.aguardando && <span className="cartao-meta">aguardando: {cartao.aguardando}</span>}
      </button>
    </li>
  );
}

function Coluna({ coluna, aberta, movida, aoAbrir }) {
  return (
    <section className="coluna" aria-label={`${coluna.nome}, ${coluna.cartoes.length}`}>
      <h3>{coluna.nome} <span className="qtd">{coluna.cartoes.length}</span></h3>
      <ul>
        {coluna.cartoes.map((c) => (
          <Cartao key={c.id} cartao={c} aberto={c.id === aberta} movido={c.id === movida} aoAbrir={aoAbrir} />
        ))}
      </ul>
    </section>
  );
}

function Triagem({ triagem }) {
  const trilha = TRILHAS[triagem.trilha];
  if (triagem.estado === "ausente") {
    return <p className="triagem">Triagem: <strong>não feita.</strong> É ela que escolhe a trilha, e a trilha define o que cada passagem cobra.</p>;
  }
  return (
    <p className="triagem">
      Triagem: <strong>{triagem.estado === "aprovada" ? `aprovada por ${triagem.aprovada_por}` : "esperando aprovação"}</strong>
      {trilha && <> · trilha <strong>{trilha.nome}</strong>: {trilha.explica}</>}
    </p>
  );
}

export function Caminho({ passos }) {
  return (
    <ol className="caminho-fases" aria-label="Caminho da demanda">
      {passos.map((p) => {
        const { frase, itens } = itensDoPasso(p);
        return (
          <li key={p.de} className={`passo passo-${p.estado}`}>
            <span className="passo-nome">
              <span className="passo-marca" aria-hidden="true">{p.estado === "passou" ? "✓" : p.estado === "atual" ? "●" : "○"}</span>
              {NOMES_FASE[p.de]} → {NOMES_FASE[p.para]}
              <span className="sr"> ({{ passou: "cumprida", atual: "próxima passagem", adiante: "mais adiante" }[p.estado]})</span>
            </span>
            {frase && <span className="passo-frase">{frase}</span>}
            {itens.length > 0 && (
              <ul>
                {itens.map((i) => (
                  <li key={i.texto} className={i.feito ? "feito" : "falta"}>
                    <span aria-hidden="true">{i.feito ? "✓" : "✗"}</span> {i.texto}
                    <span className="sr">{i.feito ? " (feito)" : " (falta)"}</span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function DetalheDemanda({ id, aoMudar, aoFechar }) {
  const [d, setD] = useState(null);
  const [motivo, setMotivo] = useState("");
  const [recusa, setRecusa] = useState(null);
  const [carimbo, setCarimbo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    setD(null);
    setRecusa(null);
    setMotivo("");
    api.demanda(id).then(setD).catch((e) => setRecusa(textoDaRecusa(e)));
  }, [id]);
  useEffect(() => { if (d) ref.current?.focus(); }, [d?.id]);

  async function executar(chamada, destino, rotulo) {
    setOcupado(true);
    setRecusa(null);
    try {
      const nova = await chamada();
      setD(nova);
      setMotivo("");
      setCarimbo(rotulo);
      setTimeout(() => setCarimbo(""), 900);
      aoMudar(nova.id);
    } catch (e) {
      setRecusa(textoDaRecusa(e, destino));
    } finally {
      setOcupado(false);
    }
  }

  if (!d) return recusa ? <p className="aviso">{recusa.titulo}</p> : <p className="carregando">Abrindo a demanda…</p>;
  const exigeMotivo = !motivo.trim();
  return (
    <article className="detalhe-demanda" aria-labelledby="titulo-demanda" tabIndex={-1} ref={ref}>
      {carimbo && <div className="carimbo" role="status">{carimbo}</div>}
      <div className="detalhe-topo">
        <p className="caminho">{d.id} · {NOMES_FASE[d.fase]} · {rotuloDias(d.dias)}</p>
        <button className="fechar" onClick={aoFechar} aria-label="Fechar a demanda">×</button>
      </div>
      <h3 id="titulo-demanda">{d.titulo}</h3>
      {d.descricao && <Nota texto={d.descricao} />}
      <Triagem triagem={d.triagem} />
      <Caminho passos={d.caminho} />
      <label className="motivo">
        Motivo
        <input value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por que esta mudança" />
      </label>
      <div className="acoes">
        {d.destinos.map((f) => (
          <button key={f} className="aprovar" disabled={ocupado}
            onClick={() => executar(() => api.mudarFase(d.id, f, motivo), f, `Em ${NOMES_FASE[f]}`)}>
            Mover para {NOMES_FASE[f]}
          </button>
        ))}
        {Object.entries(ACOES).filter(([a]) => d[`pode_${a}`]).map(([a, info]) => (
          <button key={a} className="recusar" disabled={ocupado || exigeMotivo}
            title={exigeMotivo ? "Escreva o motivo primeiro" : undefined}
            onClick={() => executar(() => api.acao(d.id, a, motivo), a, info.carimbo)}>
            {info.rotulo}
          </button>
        ))}
      </div>
      {recusa && (
        <div className="recusa" role="alert">
          <p>{recusa.titulo}</p>
          {recusa.itens.length > 0 && <ul>{recusa.itens.map((i) => <li key={i}>{i}</li>)}</ul>}
        </div>
      )}
    </article>
  );
}

function Quadro({ slug, aoMudar }) {
  const [fases, setFases] = useState(null);
  const [aberta, setAberta] = useState("");
  const [movida, setMovida] = useState("");
  const carregar = useCallback(() => api.demandas(slug).then((r) => setFases(r.fases)), [slug]);
  useEffect(() => { setFases(null); setAberta(""); carregar(); }, [carregar]);

  if (fases === null) return <p className="carregando">Montando o quadro…</p>;
  const { colunas, faixa } = montarQuadro(fases);
  const naFaixa = faixa.reduce((s, c) => s + c.cartoes.length, 0);
  const mudou = (id) => {
    setMovida(id);
    setTimeout(() => setMovida(""), 400);
    carregar();
    aoMudar();
  };
  const props = { aberta, movida, aoAbrir: (id) => setAberta((a) => (a === id ? "" : id)) };
  return (
    <>
      <div className="quadro">
        {colunas.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
      </div>
      <details className="faixa" open={naFaixa > 0 && faixa.some((c) => c.cartoes.some((x) => x.id === aberta))}>
        <summary>Bloqueadas e canceladas ({naFaixa})</summary>
        <div className="quadro quadro-faixa">
          {faixa.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
        </div>
      </details>
      {aberta && <DetalheDemanda id={aberta} aoMudar={mudou} aoFechar={() => setAberta("")} />}
    </>
  );
}

function Ficha({ slug }) {
  const [f, setF] = useState(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    setF(null);
    setErro("");
    api.projeto(slug).then(setF).catch((e) => setErro(e.message));
  }, [slug]);
  if (erro) return <p className="aviso">{erro}</p>;
  if (!f) return <p className="carregando">Abrindo a ficha…</p>;
  return (
    <div className="ficha">
      <details>
        <summary>Resumo da ficha</summary>
        <div className="leitor"><Nota texto={f.resumo} /></div>
      </details>
      <details>
        <summary>Seções ({f.secoes.length})</summary>
        <ul className="secoes">
          {f.secoes.map((s) => (
            <li key={s.numero}>
              <details>
                <summary>
                  <span>{s.arquivo}</span>
                  <span className={`situacao-secao ss-${s.situacao}`}>
                    {{ ok: "ok", nao_se_aplica: "não se aplica", problema: "problema" }[s.situacao]}
                  </span>
                </summary>
                {s.problemas.length > 0 && <ul className="problemas">{s.problemas.map((p) => <li key={p}>{p}</li>)}</ul>}
                {s.texto && <div className="leitor"><Nota texto={s.texto} /></div>}
              </details>
            </li>
          ))}
        </ul>
      </details>
      <details>
        <summary>Decisões ({f.adrs.length})</summary>
        <ul className="secoes">
          {f.adrs.map((a) => (
            <li key={a.arquivo}>
              <details>
                <summary><span>{a.id} · {a.titulo}</span><span className="status-adr">{a.status}</span></summary>
                <div className="leitor"><Nota texto={a.texto} /></div>
              </details>
            </li>
          ))}
        </ul>
      </details>
      <details>
        <summary>Auditorias ({f.auditorias.length})</summary>
        <ul className="secoes">
          {f.auditorias.map((a) => (
            <li key={a.arquivo}>
              <details>
                <summary><span>{a.data} · {a.etapa} · {a.criterio}</span><Situacao valor={a.veredito} /></summary>
                {a.pendencia && <p className="pendencia-auditoria">Pendência: {a.pendencia}</p>}
                <div className="leitor"><Nota texto={a.texto} /></div>
              </details>
            </li>
          ))}
        </ul>
      </details>
      {f.problemas.length > 0 && (
        <div className="problemas-ficha">
          <p>{f.problemas.length} {f.problemas.length === 1 ? "problema" : "problemas"} na ficha:</p>
          <ul>{f.problemas.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export function Projetos() {
  const [lista, setLista] = useState(null);
  const [aberto, setAberto] = useState("");
  const [erro, setErro] = useState("");
  const carregar = useCallback(() => {
    api.projetos()
      .then((r) => {
        setLista(r.projetos);
        setAberto((a) => a || r.projetos[0]?.slug || "");
      })
      .catch((e) => setErro(e.message));
  }, []);
  useEffect(carregar, [carregar]);

  if (erro) return <p className="aviso">{erro}</p>;
  if (lista === null) return <p className="carregando">Lendo as fichas…</p>;
  if (lista.length === 0) {
    return (
      <div className="vazio">
        <h2>Nenhuma ficha ainda.</h2>
        <p>Crie uma com <code>cli.py ficha nova</code> e ela aparece aqui com o quadro das demandas.</p>
      </div>
    );
  }
  const atual = lista.find((p) => p.slug === aberto);
  return (
    <div className="projetos">
      <ul className="fichas" aria-label="Fichas">
        {lista.map((p) => (
          <li key={p.slug}>
            <button className={p.slug === aberto ? "ficha-item ativo" : "ficha-item"} onClick={() => setAberto(p.slug)}
              aria-current={p.slug === aberto}>
              <span className="item-titulo">{p.nome}</span>
              <span className="item-meta">
                <Situacao valor={p.situacao} />
                {p.problemas > 0 && <span className="problemas-qtd">{p.problemas} problemas</span>}
              </span>
              <Barra fases={p.fases} />
            </button>
          </li>
        ))}
      </ul>
      {atual && (
        <div className="projeto-aberto">
          <header className="projeto-topo">
            <h2>{atual.nome}</h2>
            <p className="item-meta">
              porte {atual.porte} · {atual.estado}
              {atual.ultima_auditoria && ` · última auditoria em ${atual.ultima_auditoria}`}
            </p>
          </header>
          <Quadro slug={atual.slug} aoMudar={carregar} />
          <Ficha slug={atual.slug} />
        </div>
      )}
    </div>
  );
}
