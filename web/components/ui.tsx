"use client";

import { useEffect, useRef } from "react";

export const inputCls =
  "mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2 text-pla placeholder:text-plum-400/80";

export function Field({ label, hint, children, className = "" }: { label: string; hint?: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="text-sm text-pla-dim">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-plum-400">{hint}</span>}
    </label>
  );
}

// Onda desde el punto pulsado: confirma el toque sin bloquear la acción.
function ripple(e: React.PointerEvent<HTMLButtonElement>) {
  const b = e.currentTarget;
  if (b.disabled || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const r = b.getBoundingClientRect();
  const size = Math.max(r.width, r.height);
  const s = document.createElement("span");
  s.className = "ripple";
  s.style.width = s.style.height = `${size}px`;
  s.style.left = `${e.clientX - r.left - size / 2}px`;
  s.style.top = `${e.clientY - r.top - size / 2}px`;
  b.appendChild(s);
  s.addEventListener("animationend", () => s.remove());
}

export function Button({ variant = "quiet", onPointerDown, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "danger" }) {
  const styles = {
    primary: "btn-primary bg-accent text-plum-950 font-semibold",
    quiet: "border border-plum-700 text-pla hover:border-plum-500 hover:bg-plum-850",
    danger: "border border-fault/50 text-fault hover:bg-fault/10",
  }[variant];
  return (
    <button {...props} onPointerDown={(e) => { ripple(e); onPointerDown?.(e); }}
      className={`btn rounded-[4px] px-3.5 py-2 text-sm disabled:opacity-50 ${styles} ${props.className ?? ""}`} />
  );
}

export function Modal({ open, onClose, title, size = "md", children }:
  { open: boolean; onClose: () => void; title: string; size?: "sm" | "md"; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}
      className={`m-auto ${size === "sm" ? "w-[min(27rem,calc(100vw-2rem))]" : "w-[min(44rem,calc(100vw-2rem))]"} rounded-[6px] border border-plum-700 bg-plum-900 p-0 text-pla`}>
      <div className="flex items-center justify-between gap-3 border-b border-plum-700 py-3 pl-5 pr-3 sm:pl-6">
        <h2 className="h-cond text-2xl">{title}</h2>
        <button onClick={onClose} className="grid size-10 shrink-0 place-items-center rounded-[4px] text-2xl leading-none text-plum-400 hover:bg-plum-850 hover:text-pla" aria-label="Cerrar">×</button>
      </div>
      <div className="max-h-[75dvh] overflow-y-auto px-5 py-5 sm:px-6">{open && children}</div>
    </dialog>
  );
}

export function Notice({ kind, children }: { kind: "error" | "ok"; children: React.ReactNode }) {
  return (
    <p role={kind === "error" ? "alert" : "status"} className={`text-sm ${kind === "error" ? "text-fault" : "notice-ok text-ok"}`}>
      {children}
    </p>
  );
}

/** Aviso discreto de una pantalla que se actualiza sola: lo que se ve sigue siendo válido, pero no es lo último. */
export function StaleNotice({ error, onRetry }: { error: string | null; onRetry: () => void }) {
  if (!error) return null;
  return (
    <p role="status" className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 border-l-2 border-pause pl-3 text-sm text-pla-dim">
      <span>No se pudo actualizar: {error}</span>
      <button onClick={onRetry} className="py-1 text-pla underline underline-offset-4 hover:text-accent">Reintentar</button>
    </p>
  );
}

/** Primera carga de una pantalla: espera o, si falla, el motivo y cómo seguir. */
export function Loading({ text, error, onRetry }: { text: string; error?: string | null; onRetry?: () => void }) {
  if (!error) return <p className="mt-8 text-pla-dim" role="status" aria-busy="true">{text}</p>;
  return (
    <div className="mt-8 max-w-lg" role="alert">
      <p className="text-fault">{error}</p>
      {onRetry && <Button className="mt-3" onClick={onRetry}>Reintentar</Button>}
    </div>
  );
}

/** Pantalla sin contenido: qué irá aquí y cómo empezar. El dibujo es una bandeja de impresión vacía; en Navidad, un regalo. */
export function Empty({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mt-8 flex flex-col items-center rounded-[6px] border border-dashed border-plum-700 px-6 py-10 text-center">
      <svg aria-hidden viewBox="0 0 64 48" width="64" height="48" fill="none" stroke="var(--color-plum-400)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <g className="empty-base"><path d="M6 42h52M14 36h36" /><path d="M32 6v12m-5 0h10l-3 6h-4z" stroke="var(--color-accent)" /></g>
        <g className="empty-navidad"><path d="M14 22h36v20H14zM11 15h42v7H11z" /><path d="M32 15v27M32 15c-3-9-14-10-14-4 0 4 8 4 14 4 6 0 14 0 14-4 0-6-11-5-14 4z" stroke="var(--season-warm)" /></g>
      </svg>
      <p className="h-cond mt-4 text-2xl">{title}</p>
      {children && <div className="mt-2 max-w-md text-pla-dim">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
