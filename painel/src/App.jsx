import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { blocos } from "./blocos.js";

const NOMES_DESTINO = {
  notas: "Notas",
  decisoes: "Decisões",
  daily: "Diário",
  vagas: "Vagas",
  historias: "Histórias",
  posts: "Posts",
};

const SECOES = [
  { id: "caixa", nome: "Caixa de entrada" },
  { id: "notas", nome: "Notas" },
  { id: "busca", nome: "Buscar" },
];

const notas = (n) => `${n} ${n === 1 ? "nota" : "notas"}`;

function dataCurta(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

function Nota({ texto }) {
  const lista = useMemo(() => blocos(texto), [texto]);
  return (
    <div className="nota">
      {lista.map((b, i) => {
        if (b.tipo === "titulo") {
          const Tag = b.nivel === 1 ? "h2" : "h3";
          return <Tag key={i}>{b.texto}</Tag>;
        }
        if (b.tipo === "lista") return <ul key={i}>{b.itens.map((t, j) => <li key={j}>{t}</li>)}</ul>;
        if (b.tipo === "citacao") return <blockquote key={i}>{b.texto}</blockquote>;
        return <p key={i}>{b.texto}</p>;
      })}
    </div>
  );
}

function Leitor({ caminho, children }) {
  const [nota, setNota] = useState(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    if (!caminho) return;
    setNota(null);
    setErro("");
    api.nota(caminho).then(setNota).catch((e) => setErro(e.message));
  }, [caminho]);
  if (!caminho) return null;
  if (erro) return <p className="aviso">{erro}</p>;
  if (!nota) return <p className="carregando">Abrindo a nota…</p>;
  return (
    <article className="leitor">
      <p className="caminho">{nota.caminho}</p>
      {children}
      <Nota texto={nota.corpo} />
    </article>
  );
}

function CaixaDeEntrada({ destinos, aoMudar }) {
  const [itens, setItens] = useState(null);
  const [aberta, setAberta] = useState("");
  const [destino, setDestino] = useState("notas");
  const [carimbo, setCarimbo] = useState(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(() => {
    api.propostas()
      .then((d) => {
        setItens(d.propostas);
        setAberta((atual) => (d.propostas.some((p) => p.caminho === atual) ? atual : d.propostas[0]?.caminho || ""));
      })
      .catch((e) => setErro(e.message));
  }, []);
  useEffect(carregar, [carregar]);

  async function decidir(acao) {
    setOcupado(true);
    setErro("");
    try {
      const r = acao === "aprovar" ? await api.aprovar(aberta, destino) : await api.recusar(aberta);
      setCarimbo(acao === "aprovar" ? `Aprovada em ${NOMES_DESTINO[destino] || destino}` : "Recusada");
      setTimeout(() => {
        setCarimbo(null);
        carregar();
        aoMudar();
      }, 900);
      return r;
    } catch (e) {
      setErro(e.message);
    } finally {
      setOcupado(false);
    }
  }

  if (itens === null) return <p className="carregando">Lendo a caixa de entrada…</p>;
  if (itens.length === 0) {
    return (
      <div className="vazio">
        <h2>Nada esperando você.</h2>
        <p>Quando um agente ou um coletor propuser uma nota, ela aparece aqui para você aprovar ou recusar.</p>
      </div>
    );
  }
  const atual = itens.find((p) => p.caminho === aberta);
  return (
    <div className="duas-colunas">
      <ul className="fila" aria-label="Propostas pendentes">
        {itens.map((p) => (
          <li key={p.caminho}>
            <button
              className={p.caminho === aberta ? "item ativo" : "item"}
              onClick={() => setAberta(p.caminho)}
              aria-current={p.caminho === aberta}
            >
              <span className="item-titulo">{p.titulo}</span>
              <span className="item-meta">de {p.origem}, {dataCurta(p.coletado_em)}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="mesa">
        {carimbo && <div className="carimbo" role="status">{carimbo}</div>}
        <Leitor caminho={aberta}>
          {atual && (
            <div className="decisao">
              <fieldset className="destinos">
                <legend>Guardar em</legend>
                {destinos.map((d) => (
                  <label key={d} className={d === destino ? "chip marcado" : "chip"}>
                    <input type="radio" name="destino" value={d} checked={d === destino} onChange={() => setDestino(d)} />
                    {NOMES_DESTINO[d] || d}
                  </label>
                ))}
              </fieldset>
              <div className="acoes">
                <button className="aprovar" disabled={ocupado} onClick={() => decidir("aprovar")}>
                  Aprovar em {NOMES_DESTINO[destino] || destino}
                </button>
                <button className="recusar" disabled={ocupado} onClick={() => decidir("recusar")}>
                  Recusar
                </button>
              </div>
              {erro && <p className="aviso">{erro}</p>}
            </div>
          )}
        </Leitor>
      </div>
    </div>
  );
}

function Notas() {
  const [itens, setItens] = useState(null);
  const [aberta, setAberta] = useState("");
  useEffect(() => {
    api.recentes().then((d) => {
      setItens(d.notas);
      setAberta(d.notas[0]?.caminho || "");
    });
  }, []);
  if (itens === null) return <p className="carregando">Lendo o vault…</p>;
  if (itens.length === 0) return <div className="vazio"><h2>O vault está vazio.</h2></div>;
  return (
    <div className="duas-colunas">
      <ul className="fila" aria-label="Notas recentes">
        {itens.map((n) => (
          <li key={n.caminho}>
            <button className={n.caminho === aberta ? "item ativo" : "item"} onClick={() => setAberta(n.caminho)}>
              <span className="item-titulo">{n.titulo}</span>
              <span className="item-meta">{n.tipo || "nota"}{n.data ? `, ${n.data}` : ""}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="mesa"><Leitor caminho={aberta} /></div>
    </div>
  );
}

function Destacado({ texto, termos }) {
  if (!termos.length) return texto;
  const re = new RegExp(`(${termos.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return texto.split(re).map((parte, i) => (i % 2 === 1 ? <mark key={i}>{parte}</mark> : parte));
}

function Busca() {
  const [pergunta, setPergunta] = useState("");
  const [resultado, setResultado] = useState(null);
  const [aberta, setAberta] = useState("");
  const [erro, setErro] = useState("");
  const termos = useMemo(() => (resultado?.pergunta || "").split(/\s+/).filter((t) => t.length > 2), [resultado]);

  async function buscar(e) {
    e.preventDefault();
    if (!pergunta.trim()) return;
    setErro("");
    try {
      const r = await api.busca(pergunta.trim());
      setResultado(r);
      setAberta("");
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <div className="busca">
      <form onSubmit={buscar} role="search">
        <label htmlFor="pergunta" className="sr">Pergunta</label>
        <input
          id="pergunta"
          value={pergunta}
          onChange={(e) => setPergunta(e.target.value)}
          placeholder="O que eu decidi sobre…"
          autoComplete="off"
        />
        <button type="submit">Buscar</button>
      </form>
      {erro && <p className="aviso">{erro}</p>}
      {resultado && resultado.fontes.length === 0 && (
        <p className="vazio-linha">Nenhuma nota responde a isso. Tente outras palavras.</p>
      )}
      {resultado && resultado.fontes.length > 0 && (
        <div className="duas-colunas">
          <ul className="fila">
            {resultado.fontes.map((f) => (
              <li key={f.caminho}>
                <button className={f.caminho === aberta ? "item ativo" : "item"} onClick={() => setAberta(f.caminho)}>
                  <span className="item-titulo">{f.titulo || f.caminho}</span>
                  <span className="trecho"><Destacado texto={f.trecho} termos={termos} /></span>
                </button>
              </li>
            ))}
          </ul>
          <div className="mesa">{aberta ? <Leitor caminho={aberta} /> : <p className="dica">Escolha uma fonte para ler a nota inteira.</p>}</div>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [secao, setSecao] = useState("caixa");
  const [estado, setEstado] = useState(null);
  const [falhou, setFalhou] = useState(false);
  const atualizar = useCallback(() => {
    api.estado().then((e) => { setEstado(e); setFalhou(false); }).catch(() => setFalhou(true));
  }, []);
  useEffect(atualizar, [atualizar]);

  const resumo = !estado
    ? (falhou ? "Não consegui falar com o cérebro." : "Conectando ao cérebro…")
    : estado.propostas === 0
      ? `Caixa vazia. ${notas(estado.notas)} no vault.`
      : `${estado.propostas} ${estado.propostas === 1 ? "proposta espera" : "propostas esperam"} você. ${notas(estado.notas)} no vault.`;

  return (
    <div className="pagina">
      <header className="topo">
        <h1 className="marca">Huggs<span>OS</span></h1>
        <p className="resumo">{resumo}</p>
      </header>
      <nav className="abas" aria-label="Seções">
        {SECOES.map((s) => (
          <button key={s.id} className={s.id === secao ? "aba ativa" : "aba"} onClick={() => setSecao(s.id)} aria-current={s.id === secao}>
            {s.nome}
            {s.id === "caixa" && estado?.propostas > 0 && <span className="contador">{estado.propostas}</span>}
          </button>
        ))}
      </nav>
      <main>
        {secao === "caixa" && <CaixaDeEntrada destinos={estado?.destinos || Object.keys(NOMES_DESTINO)} aoMudar={atualizar} />}
        {secao === "notas" && <Notas />}
        {secao === "busca" && <Busca />}
      </main>
    </div>
  );
}
