import { useEffect, useState } from "react";
import { semSobrepor } from "../sondagem.ts";

// Consulta já e a cada `ms`; guarda o último resultado bom; o intervalo morre com o componente.
export function useSondagem<T>(buscar: () => Promise<T>, ms: number, ativo: boolean): T | null {
  const [valor, setValor] = useState<T | null>(null);
  useEffect(() => {
    if (!ativo) return;
    let vivo = true;
    const rodada = semSobrepor(async () => { const v = await buscar(); if (vivo) setValor(v); });
    void rodada();
    const t = setInterval(() => void rodada(), ms);
    return () => { vivo = false; clearInterval(t); };
  }, [ativo, ms]); // eslint-disable-line react-hooks/exhaustive-deps -- `buscar` é estável (api.*)
  return valor;
}
