import { Link, useNavigate, useParams } from "react-router";
import { DetalheDemanda } from "../componentes/demandas/DetalheDemanda.tsx";

export function Demanda() {
  const { id = "" } = useParams();
  const ir = useNavigate();
  return (
    <section>
      <Link to="/demandas" className="text-sm text-carimbo underline">← Demandas</Link>
      <DetalheDemanda id={id} aoFechar={() => ir("/demandas")} />
    </section>
  );
}
