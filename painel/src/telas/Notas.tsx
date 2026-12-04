import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../api/cliente.ts";
import { DuasColunas, Leitor, Titulo } from "./comum.tsx";

interface Recente { caminho: string; titulo: string; tipo?: string; data?: string }

export function Notas() {
  const [itens, setItens] = useState<Recente[] | null>(null);
  const [aberta, setAberta] = useState("");
  const [erro, setErro] = useState("");
  const pedida = useSearchParams()[0].get("caminho") || ""; // vem do chat
  useEffect(() => {
    api.recentes()
      .then((d: { notas: Recente[] }) => { setItens(d.notas); setAberta((a) => a || d.notas[0]?.caminho || ""); })
      .catch((e: Error) => setErro(e.message));
  }, []);
  useEffect(() => { if (pedida) setAberta(pedida); }, [pedida]); // segue o parâmetro mesmo já estando em Notas
  let corpo;
  if (erro) corpo = <p className="aviso">{erro}</p>;
  else if (itens === null) corpo = <p className="carregando">Lendo o vault…</p>;
  else if (itens.length === 0 && !pedida) corpo = <div className="cartao"><h2 className="font-titulo text-xl font-bold">O vault está vazio.</h2></div>;
  else corpo = (
    <DuasColunas
      lista={
        <ul aria-label="Notas recentes" className="space-y-1">
          {itens.map((n) => (
            <li key={n.caminho}>
              <button className={`item ${n.caminho === aberta ? "item-ativo" : ""}`} onClick={() => setAberta(n.caminho)}>
                <span className="block font-semibold">{n.titulo}</span>
                <span className="meta">{n.tipo || "nota"}{n.data ? `, ${n.data}` : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      }
      mesa={<Leitor caminho={aberta} />}
    />
  );
  return <section><Titulo>Notas</Titulo>{corpo}</section>;
}
