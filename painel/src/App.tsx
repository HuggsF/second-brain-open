import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { AppShell } from "./shell/AppShell.tsx";
import { ROTAS, podeVer, telaDoCaminho, type Tela } from "./rotas.ts";
import { useEu } from "./stores/eu.ts";
import Confirmar from "./telas/Confirmar.tsx";
import { Inicio } from "./telas/Inicio.tsx";
import { Caixa } from "./telas/Caixa.tsx";
import { Notas } from "./telas/Notas.tsx";
import { Busca } from "./telas/Busca.tsx";
import { Projetos } from "./telas/Projetos.tsx";
import { Projeto } from "./telas/Projeto.tsx";
import { Demandas } from "./telas/Demandas.tsx";
import { Demanda } from "./telas/Demanda.tsx";
import { Atuando } from "./telas/Atuando.tsx";
import { Custo } from "./telas/Custo.tsx";
import { Chamados } from "./telas/Chamados.tsx";
import { Chamado } from "./telas/Chamado.tsx";
import { Artefatos } from "./telas/Artefatos.tsx";
import { Execucoes } from "./telas/Execucoes.tsx";

const TELAS: Partial<Record<Tela, () => React.JSX.Element>> = {
  inicio: Inicio, caixa: Caixa, notas: Notas, busca: Busca, projetos: Projetos, projeto: Projeto, demandas: Demandas, demanda: Demanda, execucoes: Execucoes, atuando: Atuando, custo: Custo, chamados: Chamados, chamado: Chamado, artefatos: Artefatos,
};

// Telas ainda não portadas ficam como texto simples; sem dados de mentira.
const NOMES: Partial<Record<Tela, string>> = {};

function TelaAtual() {
  const r = telaDoCaminho(useLocation().pathname);
  const papel = useEu((s) => s.eu!.papel);
  if (!podeVer(papel, r.tela)) return <p className="aviso" role="alert">Sem acesso a esta tela.</p>;
  const Corpo = TELAS[r.tela];
  return Corpo ? <Corpo /> : <p>{NOMES[r.tela] ?? "Tela"}: em breve.</p>;
}

function Link() {
  const r = telaDoCaminho(useLocation().pathname);
  return r.tela === "confirmar" ? <Confirmar codigo={r.codigo} /> : <Navigate to="/" replace />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* o link do Telegram abre sozinho, sem o menu */}
        <Route path="/confirmar/:codigo" element={<Link />} />
        <Route element={<AppShell />}>
          {ROTAS.map((r) => <Route key={r.padrao} path={r.padrao} element={<TelaAtual />} />)}
          <Route path="*" element={<p>Página não encontrada.</p>} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
