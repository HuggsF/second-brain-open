import { useMemo } from "react";
import { blocos } from "./blocos.js";

// Markdown como blocos de dados: nada do texto chega ao DOM como HTML.
export function Nota({ texto }) {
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
