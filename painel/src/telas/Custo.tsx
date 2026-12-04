import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type ErroDaApi } from "../api/cliente.ts";
import type { Custo as Dados } from "../api/tipos.ts";
import { serieDeCusto } from "../custo.ts";
import { Titulo } from "./comum.tsx";

const usd = (v: number) => `US$ ${v.toFixed(4)}`;

function Janela({ nome, j }: { nome: string; j: Dados["dia"] }) {
  return (
    <div className="cartao">
      <p className="meta">{nome}</p>
      <p className="text-2xl font-bold">{usd(j.gasto)}</p>
      <p className="meta">limite {usd(j.limite)} · restante {usd(j.restante)}</p>
    </div>
  );
}

function Tabela({ titulo, linhas }: { titulo: string; linhas: Array<{ nome: string; gasto: number; teto: number }> }) {
  if (!linhas.length) return null;
  return (
    <div>
      <h2 className="mb-2 font-titulo text-xl font-bold">{titulo}</h2>
      <table className="w-full text-sm">
        <tbody>
          {linhas.map((l) => (
            <tr key={l.nome} className="border-b border-linha"><td className="py-1">{l.nome}</td>
              <td className="text-right">{usd(l.gasto)}</td><td className="text-right text-grafite">teto {usd(l.teto)}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Custo() {
  const [d, setD] = useState<Dados | null>(null);
  const [semOrcamento, setSemOrcamento] = useState(false);
  const [erro, setErro] = useState("");
  useEffect(() => {
    api.custo().then(setD).catch((e: ErroDaApi) => (e.status === 404 ? setSemOrcamento(true) : setErro(e.message)));
  }, []);
  const serie = useMemo(() => (d ? serieDeCusto(d.historico, new Date().toISOString().slice(0, 10), 30) : []), [d]);

  if (semOrcamento) return <section><Titulo>Custo</Titulo><p className="text-grafite">Sem orçamento configurado.</p></section>;
  if (erro) return <p className="aviso" role="alert">{erro}</p>;
  if (!d) return <p className="carregando">Carregando…</p>;
  return (
    <section className="max-w-4xl space-y-6">
      <Titulo>Custo</Titulo>
      <p className="text-sm">Estado do orçamento: <strong>{d.estado}</strong></p>
      <div className="grid gap-4 sm:grid-cols-2"><Janela nome="Hoje" j={d.dia} /><Janela nome="Mês" j={d.mes} /></div>
      <div>
        <h2 className="mb-2 font-titulo text-xl font-bold">Gasto por dia (30 dias)</h2>
        <div className="h-64 rounded-xl border border-linha bg-folha p-2" role="img" aria-label="Gráfico do gasto diário em dólares">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={serie}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgb(255 255 255 / 0.07)" vertical={false} />
              <XAxis dataKey="dia" tickFormatter={(v: string) => v.slice(5)} tick={{ fontSize: 11, fill: "#a3a3a3" }} stroke="rgb(255 255 255 / 0.15)" />
              <YAxis tick={{ fontSize: 11, fill: "#a3a3a3" }} stroke="rgb(255 255 255 / 0.15)" width={56} />
              <Tooltip formatter={(v) => usd(Number(v))} cursor={{ fill: "rgb(255 255 255 / 0.04)" }} contentStyle={{ background: "#111", border: "1px solid rgb(255 255 255 / 0.11)", borderRadius: 10, color: "#fafafa" }} />
              <Bar dataKey="gasto" fill="#58a6ff" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <Tabela titulo="Por demanda" linhas={d.por_demanda.map((x) => ({ nome: x.demanda, gasto: x.gasto, teto: x.teto }))} />
      <Tabela titulo="Por agente (hoje)" linhas={d.por_agente.map((x) => ({ nome: x.agente, gasto: x.gasto, teto: x.teto }))} />
    </section>
  );
}
