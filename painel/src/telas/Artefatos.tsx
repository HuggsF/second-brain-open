import { useEffect, useMemo, useState } from "react";
import { api } from "../api/cliente.ts";
import type { Artefato, TipoDoAlvo } from "../api/tipos.ts";
import { Grade } from "../componentes/artefatos/Galeria.tsx";
import { filtrarArtefatos } from "../envio.ts";
import { Titulo } from "./comum.tsx";

type Item = Artefato & { alvo: string; tipoAlvo: TipoDoAlvo };

// A API só lista por alvo (tipo + id); a tela reúne os alvos que o papel vê e junta os artefatos de cada um.
export function Artefatos() {
  const [itens, setItens] = useState<Item[] | null>(null);
  const [erro, setErro] = useState("");
  const [tipo, setTipo] = useState("");
  const [alvo, setAlvo] = useState("");

  useEffect(() => {
    (async () => {
      const [ch, de] = await Promise.all([api.chamados(), api.demandas()]);
      const alvos: Array<[TipoDoAlvo, string]> = [
        ...ch.chamados.map((c): [TipoDoAlvo, string] => ["chamado", c.id]),
        ...(Object.values(de.fases ?? {}) as Array<Array<{ id: string }>>).flat().map((d): [TipoDoAlvo, string] => ["demanda", d.id]),
      ];
      const partes = await Promise.all(alvos.map(([t, a]) =>
        api.artefatos(t, a).then((r) => r.artefatos.map((x): Item => ({ ...x, alvo: a, tipoAlvo: t }))).catch(() => [] as Item[])));
      setItens(partes.flat());
    })().catch((e: Error) => setErro(e.message));
  }, []);

  const alvos = useMemo(() => [...new Set((itens ?? []).map((i) => i.alvo))].sort(), [itens]);
  const visiveis = filtrarArtefatos(itens ?? [], tipo, alvo);

  return (
    <section>
      <Titulo>Artefatos</Titulo>
      <div className="mb-4 flex flex-wrap gap-3">
        <label className="text-sm font-semibold">Tipo
          <select className="campo mt-1 font-normal" value={tipo} onChange={(e) => setTipo(e.target.value)}>
            <option value="">Todos</option><option value="imagem">Imagens</option><option value="pdf">PDF</option>
          </select>
        </label>
        <label className="text-sm font-semibold">Alvo
          <select className="campo mt-1 font-normal" value={alvo} onChange={(e) => setAlvo(e.target.value)}>
            <option value="">Todos</option>
            {alvos.map((a) => <option key={a}>{a}</option>)}
          </select>
        </label>
      </div>
      {erro && <p className="aviso" role="alert">{erro}</p>}
      {!itens && !erro && <p className="carregando">Reunindo os artefatos…</p>}
      {itens && visiveis.length === 0 && <p className="meta">Nenhum artefato.</p>}
      {visiveis.length > 0 && <Grade itens={visiveis} rotulo={(a) => (a as Item).alvo} />}
    </section>
  );
}
