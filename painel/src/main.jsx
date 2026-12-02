import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource/atkinson-hyperlegible-next/400.css";
import "@fontsource/atkinson-hyperlegible-next/600.css";
import "./estilo.css";
import App from "./App.jsx";
import Confirmar from "./Confirmar.jsx";
import { codigoDaUrl } from "./quadro.js";

const codigo = codigoDaUrl(window.location.pathname);

createRoot(document.getElementById("raiz")).render(
  <StrictMode>
    {codigo ? <Confirmar codigo={codigo} /> : <App />}
  </StrictMode>,
);
