import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { AppShell } from "./shell/AppShell.tsx";
import { ROTAS, podeVer, telaDoCaminho, type Tela } from "./rotas.ts";
import { useEu } from "./stores/eu.ts";
import Confirmar from "./Confirmar.jsx";
import { Execucoes } from "./ExecucoesTela.jsx";
import { Projetos } from "./Projetos.jsx";

// Telas ainda não portadas ficam como texto simples; sem dados de mentira (portes na tarefa seguinte).
const NOMES: Partial<Record<Tela, string>> = {
  inicio: "Início", caixa: "Caixa", notas: "Notas", busca: "Busca", projeto: "Projeto", demandas: "Demandas",
  demanda: "Demanda", atuando: "Atuando", custo: "Custo", chamados: "Chamados", chamado: "Chamado", artefatos: "Artefatos",
};

function Tela() {
  const r = telaDoCaminho(useLocation().pathname);
  const papel = useEu((s) => s.eu!.papel);
  if (!podeVer(papel, r.tela)) return <p className="aviso" role="alert">Sem acesso a esta tela.</p>;
  if (r.tela === "execucoes") return <div className="pagina"><Execucoes /></div>;
  if (r.tela === "projetos") return <div className="pagina"><Projetos /></div>;
  return <p>{NOMES[r.tela] ?? "Tela"}: em breve.</p>;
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
          {ROTAS.map((r) => <Route key={r.padrao} path={r.padrao} element={<Tela />} />)}
          <Route path="*" element={<p>Página não encontrada.</p>} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
