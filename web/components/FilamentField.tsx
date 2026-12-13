"use client";

import { useEffect, useRef } from "react";

/*
  Fondo interactivo del acceso: capas de impresión (líneas horizontales) y una boquilla
  que deposita filamento. La boquilla sigue el puntero; si nadie la mueve, recorre la
  pieza en zigzag como una impresora real. Las capas cercanas se iluminan y se curvan.
  Con "reducir movimiento" se dibuja una sola vez, sin animación.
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
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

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

    function draw(t: number) {
      ctx!.clearRect(0, 0, w, h);
      const idle = t - lastPointer > 2500;
      if (idle && !reduce) autopilot(t);
      nozzle.x += (target.x - nozzle.x) * 0.12;
      nozzle.y += (target.y - nozzle.y) * 0.12;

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

      // Rastro de filamento recién depositado.
      trail.push({ x: nozzle.x, y: nozzle.y });
      if (trail.length > TRAIL) trail.shift();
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

      if (!reduce) raf = requestAnimationFrame(draw);
    }

    function onMove(e: PointerEvent) {
      const r = canvas!.getBoundingClientRect();
      target.x = e.clientX - r.left;
      target.y = e.clientY - r.top;
      lastPointer = performance.now();
    }

    resize();
    const ro = new ResizeObserver(() => { resize(); if (reduce) draw(0); });
    ro.observe(canvas);
    const host = canvas.parentElement ?? canvas;
    host.addEventListener("pointermove", onMove);
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      host.removeEventListener("pointermove", onMove);
    };
  }, []);

  return <canvas ref={ref} aria-hidden="true" className={`absolute inset-0 h-full w-full ${className}`} />;
}
