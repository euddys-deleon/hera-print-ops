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

export default function FilamentField({ className = "" }: { className?: string }) {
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
    schedule();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      host.removeEventListener("pointermove", onMove);
      motionQuery.removeEventListener("change", onMotionChange);
    };
  }, []);

  return <canvas ref={ref} aria-hidden="true" className={`absolute inset-0 h-full w-full ${className}`} />;
}
