"use client";

import { useEffect, useRef } from "react";

/*
  Fondo interactivo del acceso: capas de impresión (líneas horizontales) y una boquilla
  que deposita filamento. La boquilla sigue el puntero; si nadie la mueve, recorre la
  pieza en zigzag como una impresora real. Las capas cercanas se iluminan y se curvan.
  Con "reducir movimiento" activo en el sistema (Windows lo activa al apagar los efectos
  de animación, y es habitual en servidores y escritorios remotos) no hay movimiento
  autónomo ni rastro, pero la boquilla sigue respondiendo al puntero: solo se mueve
  cuando la persona la mueve, y el dibujo se detiene en cuanto la boquilla se asienta.
*/

const GAP = 9; // separación entre capas (px CSS)
const TRAIL = 70; // puntos del rastro de filamento

/*
  Árbol de Navidad impreso: la silueta sale de las mismas capas del fondo. La boquilla las
  deposita de abajo arriba y, al terminar, se queda como estrella en la punta.
*/
const TREE_SECONDS = 14;
const TIERS = 4;
type Tree = { cx: number; top: number; bottom: number; half: number };

function treeOf(w: number, h: number): Tree {
  const height = Math.min(h * 0.62, w * 0.72);
  return { cx: w * 0.7, bottom: h * 0.84, top: h * 0.84 - height, half: height * 0.36 };
}

/** Mitad del ancho del árbol a la altura `y` (0 fuera de la copa). */
function halfWidth(t: Tree, y: number): number {
  if (y < t.top || y > t.bottom) return 0;
  const k = ((y - t.top) / (t.bottom - t.top)) * TIERS;
  const tier = Math.min(TIERS - 1, Math.floor(k));
  // Cada piso empieza algo más estrecho de lo que terminó el anterior.
  return t.half * ((tier * 0.72 + (k - tier) * 1.28) / (TIERS - 0.72));
}

export default function FilamentField({ className = "", tree = false }: { className?: string; tree?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reduce = motionQuery.matches;

    let w = 0, h = 0, dpr = 1, raf = 0;
    const target = { x: 0, y: 0 };
    const nozzle = { x: 0, y: 0 };
    let lastPointer = -Infinity;
    let auto = 0;
    const trail: { x: number; y: number }[] = [];
    let started = 0;
    let printed = 0; // 0 → 1, parte del árbol ya depositada

    /** Capas del árbol, de abajo arriba, con la fracción impresa de la capa en curso. */
    function drawTree(t: number) {
      const tr = treeOf(w, h);
      const rows = Math.floor((tr.bottom - tr.top) / GAP);
      if (!started) started = t;
      printed = reduce ? 1 : Math.min(1, (t - started) / 1000 / TREE_SECONDS);
      const at = printed * rows;
      const first = Math.floor(tr.bottom / GAP) * GAP;
      for (let i = 0; i < Math.min(rows, Math.ceil(at)); i++) {
        const y = first - i * GAP;
        const half = halfWidth(tr, y);
        if (half < 2) continue;
        const done = Math.min(1, at - i);
        const from = i % 2 ? tr.cx + half : tr.cx - half;
        const to = from + (i % 2 ? -1 : 1) * half * 2 * done;
        const light = 1 - i / rows;
        ctx!.strokeStyle = `rgba(${Math.round(70 + 60 * (1 - light))}, ${Math.round(168 + 40 * (1 - light))}, 138, 0.88)`;
        ctx!.lineWidth = 3.4;
        ctx!.lineCap = "round";
        ctx!.beginPath(); ctx!.moveTo(from, y); ctx!.lineTo(to, y); ctx!.stroke();
        // Bombillas repartidas por la copa, siempre en el mismo sitio.
        if (i % 4 === 2 && done === 1) {
          const n = Math.max(1, Math.round(half / 42));
          for (let b = 0; b < n; b++) {
            const x = tr.cx + half * 0.8 * (n === 1 ? (i % 8 === 2 ? 0.3 : -0.3) : (b / (n - 1)) * 2 - 1) + ((i * 7) % 11) - 5;
            const glow = reduce ? 0.9 : 0.62 + 0.38 * Math.sin(t / 1400 + i * 1.7 + b * 2.3);
            ctx!.fillStyle = `rgba(255, 207, 122, ${0.2 * glow})`;
            ctx!.beginPath(); ctx!.arc(x, y, 9, 0, Math.PI * 2); ctx!.fill();
            ctx!.fillStyle = `rgba(255, 226, 170, ${glow})`;
            ctx!.beginPath(); ctx!.arc(x, y, 2.6, 0, Math.PI * 2); ctx!.fill();
          }
        }
      }
      if (printed === 1) {
        const g = ctx!.createRadialGradient(tr.cx, tr.top, 0, tr.cx, tr.top, 60);
        g.addColorStop(0, "rgba(255, 222, 150, 0.6)"); g.addColorStop(1, "rgba(255, 207, 122, 0)");
        ctx!.fillStyle = g; ctx!.beginPath(); ctx!.arc(tr.cx, tr.top, 60, 0, Math.PI * 2); ctx!.fill();
        ctx!.fillStyle = "#fff1cf";
        ctx!.beginPath();
        for (let i = 0; i < 8; i++) {
          const r = i % 2 ? 3.6 : 13, a = (i * Math.PI) / 4 - Math.PI / 2;
          ctx!.lineTo(tr.cx + Math.cos(a) * r, tr.top + Math.sin(a) * r);
        }
        ctx!.fill();
      }
    }

    function resize() {
      const r = canvas!.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = r.width; h = r.height;
      canvas!.width = Math.round(w * dpr);
      canvas!.height = Math.round(h * dpr);
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (!nozzle.x) { nozzle.x = target.x = w * 0.5; nozzle.y = target.y = h * 0.6; }
    }

    function autopilot(t: number) {
      if (tree) {
        // Acompaña a la capa que se está depositando; terminada la pieza, descansa en la punta.
        const tr = treeOf(w, h);
        const at = printed * Math.floor((tr.bottom - tr.top) / GAP);
        const y = printed === 1 ? tr.top : Math.floor(tr.bottom / GAP) * GAP - Math.floor(at) * GAP;
        const half = printed === 1 ? 0 : halfWidth(tr, y);
        const f = (at % 1) * 2 - 1;
        target.x = tr.cx + half * (Math.floor(at) % 2 ? -f : f);
        target.y = y;
        return;
      }
      // Zigzag de relleno dentro de un rectángulo central, subiendo capa a capa.
      auto += 0.0016;
      const left = w * 0.22, right = w * 0.78, top = h * 0.32, bottom = h * 0.82;
      const pass = auto % 1;
      const row = Math.floor(auto) % Math.max(1, Math.floor((bottom - top) / (GAP * 3)));
      const dir = Math.floor(auto) % 2 === 0 ? pass : 1 - pass;
      target.x = left + (right - left) * (0.5 - 0.5 * Math.cos(dir * Math.PI));
      target.y = bottom - row * GAP * 3 + Math.sin(t / 900) * 2;
    }

    // Pide un cuadro solo si no hay uno pendiente.
    function schedule() {
      if (!raf) raf = requestAnimationFrame(frame);
    }

    function frame(t: number) {
      raf = 0;
      let settled = false;
      try {
        settled = draw(t);
      } catch (err) {
        // Un error de un cuadro no debe congelar el fondo para siempre.
        console.error("FilamentField", err);
      }
      if (!reduce || !settled) schedule();
    }

    // Devuelve true cuando la boquilla ya llegó a su destino (solo importa en modo reducido).
    function draw(t: number): boolean {
      ctx!.clearRect(0, 0, w, h);
      if (!w || !h) return true;
      const idle = t - lastPointer > 2500;
      if (idle && !reduce) autopilot(t);
      nozzle.x += (target.x - nozzle.x) * 0.12;
      nozzle.y += (target.y - nozzle.y) * 0.12;
      const settled = Math.abs(target.x - nozzle.x) < 0.3 && Math.abs(target.y - nozzle.y) < 0.3;

      // Capas: se curvan y se iluminan cerca de la boquilla.
      const R = Math.min(220, Math.max(w, h) * 0.25);
      for (let y = GAP; y < h; y += GAP) {
        const dy = y - nozzle.y;
        ctx!.beginPath();
        let lit = 0;
        for (let x = 0; x <= w; x += 12) {
          const dx = x - nozzle.x;
          const d = Math.hypot(dx, dy);
          const k = Math.max(0, 1 - d / R);
          lit = Math.max(lit, k);
          const yy = y + (dy === 0 ? 0 : Math.sign(dy)) * k * k * 10;
          if (x === 0) ctx!.moveTo(x, yy); else ctx!.lineTo(x, yy);
        }
        const base = 0.1 + 0.05 * Math.sin(y * 0.05);
        ctx!.strokeStyle = `rgba(255, 79, 180, ${base + lit * 0.55})`;
        ctx!.lineWidth = 1 + lit * 1.2;
        ctx!.stroke();
      }

      if (tree) drawTree(t);

      // Rastro de filamento recién depositado (no en modo reducido).
      if (reduce) trail.length = 0;
      else {
        trail.push({ x: nozzle.x, y: nozzle.y });
        if (trail.length > TRAIL) trail.shift();
      }
      for (let i = 1; i < trail.length; i++) {
        const a = i / trail.length;
        ctx!.strokeStyle = `rgba(255, 110, 196, ${a * 0.9})`;
        ctx!.lineWidth = 1 + a * 3;
        ctx!.beginPath();
        ctx!.moveTo(trail[i - 1].x, trail[i - 1].y);
        ctx!.lineTo(trail[i].x, trail[i].y);
        ctx!.stroke();
      }

      // Boquilla con su resplandor.
      const g = ctx!.createRadialGradient(nozzle.x, nozzle.y, 0, nozzle.x, nozzle.y, 46);
      g.addColorStop(0, "rgba(255, 110, 196, 0.55)");
      g.addColorStop(1, "rgba(255, 79, 180, 0)");
      ctx!.fillStyle = g;
      ctx!.beginPath(); ctx!.arc(nozzle.x, nozzle.y, 46, 0, Math.PI * 2); ctx!.fill();
      ctx!.fillStyle = "#ffe3f3";
      ctx!.beginPath(); ctx!.arc(nozzle.x, nozzle.y, 3, 0, Math.PI * 2); ctx!.fill();

      return settled;
    }

    function onMove(e: PointerEvent) {
      const r = canvas!.getBoundingClientRect();
      target.x = e.clientX - r.left;
      target.y = e.clientY - r.top;
      lastPointer = performance.now();
      schedule();
    }

    // Si la persona cambia la preferencia con la página abierta, se respeta al momento.
    function onMotionChange(e: MediaQueryListEvent) {
      reduce = e.matches;
      schedule();
    }

    resize();
    const ro = new ResizeObserver(() => { resize(); schedule(); });
    ro.observe(canvas);
    const host = canvas.parentElement ?? canvas;
    host.addEventListener("pointermove", onMove);
    motionQuery.addEventListener("change", onMotionChange);
    if (tree) { const tr = treeOf(w, h); nozzle.x = target.x = tr.cx; nozzle.y = target.y = reduce ? tr.top : tr.bottom; }
    schedule();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      host.removeEventListener("pointermove", onMove);
      motionQuery.removeEventListener("change", onMotionChange);
    };
  }, [tree]);

  return <canvas ref={ref} aria-hidden="true" className={`absolute inset-0 h-full w-full ${className}`} />;
}
