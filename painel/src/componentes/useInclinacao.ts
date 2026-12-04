import { useCallback, useRef, type MouseEvent } from "react";

// Inclina o elemento na direção do cursor e move o brilho de .vidro-vivo (--luz-x, --luz-y).
// Respeita prefers-reduced-motion: sem inclinação nem brilho.
export function useInclinacao<T extends HTMLElement>(graus = 4) {
  const ref = useRef<T>(null);
  const aoMover = useCallback((e: MouseEvent<T>) => {
    const el = ref.current;
    if (!el || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const r = el.getBoundingClientRect();
    const x = e.clientX - r.left;
    const y = e.clientY - r.top;
    el.style.transform = `perspective(800px) rotateX(${((r.height / 2 - y) / (r.height / 2)) * graus}deg) rotateY(${((x - r.width / 2) / (r.width / 2)) * graus}deg)`;
    el.style.setProperty("--luz-x", `${((x / r.width) * 100).toFixed(1)}%`);
    el.style.setProperty("--luz-y", `${((y / r.height) * 100).toFixed(1)}%`);
  }, [graus]);
  const aoSair = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    el.style.transform = "";
    el.style.removeProperty("--luz-x");
    el.style.removeProperty("--luz-y");
  }, []);
  return { ref, onMouseMove: aoMover, onMouseLeave: aoSair };
}
