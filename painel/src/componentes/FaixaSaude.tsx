import { api } from "../api/cliente.ts";
import { nivelDaSaude, rotuloDoNivel, type NivelDeSaude } from "../saude.ts";
import { useSondagem } from "./useSondagem.ts";

const COR: Record<NivelDeSaude, string> = {
  ok: "text-emerald-300",
  atencao: "text-amber-300",
  critico: "text-alerta",
};

// Só o mantenedor chama /api/saude. O nível sai em cor e em texto.
export function FaixaSaude({ ativo }: { ativo: boolean }) {
  const s = useSondagem(api.saude, 30_000, ativo);
  if (!ativo || !s) return null;
  const nivel = nivelDaSaude(s);
  const atrasados = s.servicos.filter((x) => x.atrasado).map((x) => x.servico);
  return (
    <div role="status" className={`mx-8 mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-full border border-white/[0.07] bg-white/[0.03] px-4 py-1.5 text-xs ${COR[nivel]}`}>
      <span className={`ponto ponto-${nivel}`} aria-hidden="true" />
      <strong>Saúde: {rotuloDoNivel(nivel)}</strong>
      <span>{s.servicos.length} serviço(s) com pulso</span>
      {atrasados.length > 0 && <span>Atrasado: {atrasados.join(", ")}</span>}
      <span>Travas hoje: {s.travas_hoje.bloqueios} bloqueio(s), {s.travas_hoje.lentas} lenta(s)</span>
      {s.pausado && <strong>Sistema pausado</strong>}
    </div>
  );
}
