import { useEffect, useState } from "react";
import { api } from "./api/cliente.ts";
import { Caminho } from "./Projetos.jsx";
import { NOMES_FASE, TRILHAS } from "./quadro.ts";

const PERGUNTAS = [
  ["t1", "Muda uma regra de negócio?"],
  ["t2", "Cria ou muda uma tela?"],
  ["t3", "Integra com outro sistema ou roda sozinho?"],
  ["t4", "É pequena (até 8 horas)?"],
];

// Página aberta pelo link do Telegram: mostra a triagem e aprova, troca a trilha ou devolve com motivo.
export default function Confirmar({ codigo }) {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState("");
  const [trilha, setTrilha] = useState("");
  const [devolvendo, setDevolvendo] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [feito, setFeito] = useState(null);

  useEffect(() => {
    api.confirmacao(codigo)
      .then((d) => {
        setDados(d);
        if (d.triagem) setTrilha(d.triagem.trilha || d.triagem.trilha_sugerida || "");
      })
      .catch((e) => setErro(e.message));
  }, [codigo]);

  async function responder(corpo) {
    setOcupado(true);
    setErro("");
    try {
      setFeito(await api.responder(codigo, corpo));
    } catch (e) {
      const faltando = e.dados?.faltando;
      setErro(faltando?.length ? `${e.message}: ${faltando.join("; ")}` : e.message);
    } finally {
      setOcupado(false);
    }
  }

  if (feito && dados?.tipo === "briefing") {
    return (
      <main className="leitor confirmar">
        <p className="carimbo-feito">Avaliado</p>
        <h1>{dados.descricao}</h1>
        <p>Obrigado: {feito.avaliados} {feito.avaliados === 1 ? "item avaliado" : "itens avaliados"}.</p>
        <p><a href="/">Abrir o painel</a></p>
      </main>
    );
  }
  if (feito && dados?.tipo === "acao") {
    return (
      <main className="leitor confirmar">
        <p className="carimbo-feito">{feito.resposta === "aprovada" ? "Aprovada" : "Recusada"}</p>
        <h1>{feito.descricao}</h1>
        {feito.execucao && <p>A execução agora está em <strong>{feito.execucao.replace("_", " ")}</strong>.</p>}
        <p><a href="/">Abrir o painel</a></p>
      </main>
    );
  }
  if (feito) {
    const d = feito.demanda;
    return (
      <main className="leitor confirmar">
        <p className="carimbo-feito">{feito.resposta === "aprovada" ? "Aprovada" : "Devolvida"}</p>
        <h1>{d.id} · {d.titulo}</h1>
        <p>Agora em <strong>{NOMES_FASE[d.fase]}</strong>.</p>
        {feito.aviso && <p className="aviso">{feito.aviso}</p>}
        <p><a href="/">Abrir o painel</a></p>
      </main>
    );
  }
  if (erro && !dados) {
    return <main className="leitor confirmar"><p className="aviso" role="alert">{erro}</p></main>;
  }
  if (!dados) return <main className="leitor confirmar"><p className="carregando">Carregando…</p></main>;

  if (dados.tipo === "briefing") {
    return <AvaliarBriefing dados={dados} ocupado={ocupado} erro={erro}
      enviar={(notas) => responder({ resposta: "avaliada", notas })} />;
  }
  if (dados.tipo === "acao") {
    return (
      <main className="leitor confirmar">
        <p className="item-meta">Ação esperando você · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
        <h1>{dados.demanda || `Execução ${dados.execucao_id ?? ""}`}</h1>
        <p>{dados.descricao}</p>
        {dados.pendente && (
          <pre className="pendente">{dados.pendente.ferramenta} {dados.pendente.argumentos}</pre>
        )}
        {dados.custo > 0 && <p className="dica">Custo estimado: US$ {dados.custo.toFixed(4)}</p>}
        {erro && <p className="aviso" role="alert">{erro}</p>}
        <div className="acoes">
          <button className="aprovar" disabled={ocupado} onClick={() => responder({ resposta: "aprovada" })}>Aprovar</button>
          <button className="recusar" disabled={ocupado} onClick={() => responder({ resposta: "recusada" })}>Recusar</button>
        </div>
      </main>
    );
  }
  const { demanda: d, triagem: t } = dados;
  const escolhida = TRILHAS[trilha];
  const sugerida = t.trilha || t.trilha_sugerida || "";
  const fixa = Boolean(t.trilha); // trilha já gravada só muda pela CLI, com motivo
  return (
    <main className="leitor confirmar">
      <p className="item-meta">Triagem esperando você · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
      <h1>{d.id} · {d.titulo}</h1>
      <ul className="respostas">
        {PERGUNTAS.map(([k, pergunta]) => (
          <li key={k}>{pergunta} <strong>{t[k] ? "sim" : "não"}</strong></li>
        ))}
      </ul>
      {t.justificativa && <p className="dica">{t.justificativa}</p>}
      <label className="campo">
        Trilha {sugerida && <span className="item-meta">(sugerida: {TRILHAS[sugerida]?.nome || sugerida})</span>}
        <select value={trilha} onChange={(e) => setTrilha(e.target.value)} disabled={fixa || ocupado}>
          {!trilha && <option value="">escolha</option>}
          {Object.entries(TRILHAS).map(([k, v]) => <option key={k} value={k}>{v.nome}</option>)}
        </select>
      </label>
      {escolhida && <p className="triagem">{escolhida.explica}</p>}
      <h2>O que cada passagem vai cobrar</h2>
      <Caminho passos={dados.caminho} />
      {erro && <p className="aviso" role="alert">{erro}</p>}
      {devolvendo ? (
        <div className="acoes">
          <label className="campo">
            Por que devolver?
            <textarea value={motivo} onChange={(e) => setMotivo(e.target.value)} rows={3} />
          </label>
          <button className="recusar" disabled={ocupado || !motivo.trim()}
            onClick={() => responder({ resposta: "devolvida", motivo })}>Devolver</button>
          <button className="recusar" disabled={ocupado} onClick={() => setDevolvendo(false)}>Voltar</button>
        </div>
      ) : (
        <div className="acoes">
          <button className="aprovar" disabled={ocupado || !trilha}
            onClick={() => responder({ resposta: "aprovada", trilha })}>
            Aprovar{escolhida ? ` com a trilha ${escolhida.nome}` : ""}
          </button>
          <button className="recusar" disabled={ocupado} onClick={() => setDevolvendo(true)}>Devolver com motivo</button>
        </div>
      )}
    </main>
  );
}

// Briefing: cada item é útil ou não; a concordância do mês sai dessas notas.
function AvaliarBriefing({ dados, ocupado, erro, enviar }) {
  const [notas, setNotas] = useState({});
  const completo = dados.itens.every((i) => typeof notas[i.ordem] === "boolean");
  return (
    <main className="leitor confirmar">
      <p className="item-meta">Avaliação do briefing · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
      <h1>{dados.descricao}</h1>
      <ol className="avaliacao">
        {dados.itens.map((i) => (
          <li key={i.ordem}>
            <p>{i.texto}</p>
            <div className="acoes">
              <button className={notas[i.ordem] === true ? "aprovar" : "recusar"} aria-pressed={notas[i.ordem] === true}
                onClick={() => setNotas({ ...notas, [i.ordem]: true })}>Útil</button>
              <button className={notas[i.ordem] === false ? "aprovar" : "recusar"} aria-pressed={notas[i.ordem] === false}
                onClick={() => setNotas({ ...notas, [i.ordem]: false })}>Não era prioridade</button>
            </div>
          </li>
        ))}
      </ol>
      {erro && <p className="aviso" role="alert">{erro}</p>}
      <div className="acoes">
        <button className="aprovar" disabled={ocupado || !completo} onClick={() => enviar(notas)}>Enviar avaliação</button>
      </div>
    </main>
  );
}
