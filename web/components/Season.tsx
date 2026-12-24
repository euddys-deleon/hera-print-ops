"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import { type Season, SEASON_COOKIE, SEASON_OFF_KEY } from "@/lib/season";

/* Lectura de la temporada activa y adornos que solo existen mientras lo está. */

const CHANGED = "hera:temporada";
const subscribe = (fn: () => void) => {
  window.addEventListener(CHANGED, fn);
  return () => window.removeEventListener(CHANGED, fn);
};
const read = () => (document.documentElement.dataset.temporada as Season | undefined) ?? null;
const offered = () => (document.cookie.match(new RegExp(`(?:^|; )${SEASON_COOKIE}=([a-z]+)`))?.[1] as Season | undefined) ?? null;

export const useSeason = () => useSyncExternalStore(subscribe, read, () => null);

/** Interruptor personal. No se muestra fuera de temporada. */
export function SeasonToggle({ className = "" }: { className?: string }) {
  const available = useSyncExternalStore(subscribe, offered, () => null);
  const on = useSeason() !== null;
  if (!available) return null;
  function toggle() {
    try { if (on) localStorage.setItem(SEASON_OFF_KEY, "off"); else localStorage.removeItem(SEASON_OFF_KEY); } catch { /* sin almacenamiento: dura esta visita */ }
    if (on) delete document.documentElement.dataset.temporada;
    else document.documentElement.dataset.temporada = available!;
    window.dispatchEvent(new Event(CHANGED));
  }
  return (
    <button type="button" role="switch" aria-checked={on} onClick={toggle} className={`flex items-center justify-between gap-3 text-pla-dim hover:text-pla ${className}`}>
      Adornos navideños
      <span aria-hidden className={`relative h-4 w-7 shrink-0 rounded-full transition-colors ${on ? "bg-[var(--season-warm,var(--color-accent))]" : "bg-plum-700"}`}>
        <span className={`absolute top-0.5 size-3 rounded-full transition-[left] ${on ? "left-3.5 bg-plum-950" : "left-0.5 bg-pla-dim"}`} />
      </span>
    </button>
  );
}

/** Guirnalda de luces cálidas: un cable fino con bombillas que respiran despacio. */
export function StringLights({ className = "" }: { className?: string }) {
  if (useSeason() !== "navidad") return null;
  const step = 27, spans = 60; // 1 620 px: cubre de sobra la columna, el móvil y el panel de acceso
  return (
    <svg aria-hidden className={`pointer-events-none block h-5 w-full ${className}`}>
      <path d={`M0 2${` q${step / 2} 9 ${step} 0`.repeat(spans)}`} fill="none" stroke="var(--color-plum-500)" strokeWidth="1" />
      {Array.from({ length: spans }, (_, i) => (
        <g key={i} className="bulb" style={{ animationDelay: `${(i % 5) * -0.9}s` }}>
          <circle cx={(i + 0.5) * step} cy="10" r="5" fill="var(--season-warm)" opacity=".18" />
          <ellipse cx={(i + 0.5) * step} cy="10" rx="1.7" ry="2.5" fill="var(--season-warm)" />
        </g>
      ))}
    </svg>
  );
}

/** Nieve ligera del acceso. No se dibuja con «reducir movimiento» y se detiene con la pestaña oculta. */
export function Snow({ className = "" }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const on = useSeason() === "navidad";
  useEffect(() => {
    const canvas = ref.current, ctx = canvas?.getContext("2d");
    if (!on || !canvas || !ctx || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let w = 0, h = 0, raf = 0, last = 0;
    const flakes = Array.from({ length: 46 }, () => ({
      x: Math.random(), y: Math.random(), r: 0.7 + Math.random() * 1.7, v: 10 + Math.random() * 18, p: Math.random() * 6.28 }));
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const frame = (t: number) => {
      const dt = Math.min(0.05, (t - last) / 1000); last = t;
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#f4ecff";
      for (const f of flakes) {
        f.y += (f.v * dt) / Math.max(h, 1);
        if (f.y > 1.02) { f.y = -0.02; f.x = Math.random(); }
        ctx.globalAlpha = 0.25 + f.r * 0.2;
        ctx.beginPath(); ctx.arc(f.x * w + Math.sin(t / 2600 + f.p) * 14, f.y * h, f.r, 0, 6.29); ctx.fill();
      }
      raf = requestAnimationFrame(frame);
    };
    const ro = new ResizeObserver(resize);
    ro.observe(canvas); resize();
    raf = requestAnimationFrame(frame);  // el navegador no pide cuadros con la pestaña oculta
    return () => { cancelAnimationFrame(raf); ro.disconnect(); ctx.clearRect(0, 0, w, h); };
  }, [on]);
  return <canvas ref={ref} aria-hidden className={`pointer-events-none absolute inset-0 h-full w-full ${className}`} />;
}
