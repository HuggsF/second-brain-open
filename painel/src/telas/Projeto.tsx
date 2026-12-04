import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/cliente.ts";
import { Quadro } from "../componentes/demandas/Quadro.tsx";
import { Markdown } from "./comum.tsx";
import { Situacao } from "./projeto-comum.tsx";

const SITUACAO_SECAO: Record<string, string> = { ok: "ok", nao_se_aplica: "não se aplica", problema: "problema" };

const Dobra = ({ resumo, children, aberto }: { resumo: ReactNode; children: ReactNode; aberto?: boolean }) => (
  <details className="cartao" open={aberto}>
    <summary className="flex cursor-pointer items-center justify-between gap-3 font-semibold">{resumo}</summary>
    <div className="mt-3">{children}</div>
  </details>
);


function Ficha({ f }: { f: any }) {
  return (
    <div className="mt-6 space-y-3">
      <Dobra resumo="Resumo da ficha"><Markdown texto={f.resumo} /></Dobra>
      <Dobra resumo={`Seções (${f.secoes.length})`}>
        <ul className="space-y-2">
          {f.secoes.map((s: any) => (
            <li key={s.numero}>
              <details>
                <summary className="flex cursor-pointer items-center justify-between gap-3 text-sm">
                  <span>{s.arquivo}</span>
                  <span className={`text-xs font-semibold ${s.situacao === "problema" ? "text-alerta" : "text-grafite"}`}>{SITUACAO_SECAO[s.situacao]}</span>
                </summary>
                {s.problemas.length > 0 && <ul className="my-2 list-disc pl-6 text-sm text-alerta">{s.problemas.map((p: string) => <li key={p}>{p}</li>)}</ul>}
                {s.texto && <Markdown texto={s.texto} />}
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      <Dobra resumo={`Decisões (${f.adrs.length})`}>
        <ul className="space-y-2">
          {f.adrs.map((a: any) => (
            <li key={a.arquivo}>
              <details>
                <summary className="flex cursor-pointer justify-between gap-3 text-sm"><span>{a.id} · {a.titulo}</span><span className="meta">{a.status}</span></summary>
                <Markdown texto={a.texto} />
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      <Dobra resumo={`Auditorias (${f.auditorias.length})`}>
        <ul className="space-y-2">
          {f.auditorias.map((a: any) => (
            <li key={a.arquivo}>
              <details>
                <summary className="flex cursor-pointer items-center justify-between gap-3 text-sm"><span>{a.data} · {a.etapa} · {a.criterio}</span><Situacao valor={a.veredito} /></summary>
                {a.pendencia && <p className="my-2 text-sm text-alerta">Pendência: {a.pendencia}</p>}
                <Markdown texto={a.texto} />
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      {f.problemas.length > 0 && (
        <div className="aviso">
          <p>{f.problemas.length} {f.problemas.length === 1 ? "problema" : "problemas"} na ficha:</p>
          <ul className="list-disc pl-6">{f.problemas.map((p: string) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export function Projeto() {
  const { slug = "" } = useParams();
  const [f, setF] = useState<any>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    setF(null);
    setErro("");
    api.projeto(slug).then(setF).catch((e: Error) => setErro(e.message));
  }, [slug]);

  return (
    <section>
      <Link to="/projetos" className="text-sm text-carimbo underline">← Projetos</Link>
      {erro && <p className="aviso mt-4">{erro}</p>}
      {!erro && !f && <p className="carregando mt-4">Abrindo a ficha…</p>}
      {f && (
        <>
          <header className="my-4">
            <h1 className="font-titulo text-3xl font-extrabold tracking-tight">{f.nome}</h1>
            <p className="meta mt-1 flex items-center gap-2">
              <Situacao valor={f.situacao} /> porte {f.porte} · {f.estado}
            </p>
          </header>
          <Quadro slug={f.slug} />
          <Ficha f={f} />
        </>
      )}
    </section>
  );
}
