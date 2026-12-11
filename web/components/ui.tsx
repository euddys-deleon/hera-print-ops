"use client";

import { useEffect, useRef } from "react";

export const inputCls =
  "mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2 text-pla placeholder:text-plum-500";

export function Field({ label, hint, children, className = "" }: { label: string; hint?: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="text-sm text-pla-dim">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-plum-400">{hint}</span>}
    </label>
  );
}

export function Button({ variant = "quiet", ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "danger" }) {
  const styles = {
    primary: "bg-accent text-plum-950 font-semibold hover:bg-accent-soft",
    quiet: "border border-plum-700 text-pla hover:border-plum-500 hover:bg-plum-850",
    danger: "border border-fault/50 text-fault hover:bg-fault/10",
  }[variant];
  return <button {...props} className={`rounded-[4px] px-3.5 py-2 text-sm disabled:opacity-50 ${styles} ${props.className ?? ""}`} />;
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}
      className="m-auto w-[min(44rem,calc(100vw-2rem))] rounded-[6px] border border-plum-700 bg-plum-900 p-0 text-pla">
      <div className="flex items-center justify-between border-b border-plum-700 px-6 py-4">
        <h2 className="h-cond text-2xl">{title}</h2>
        <button onClick={onClose} className="px-2 text-2xl leading-none text-plum-400 hover:text-pla" aria-label="Cerrar">×</button>
      </div>
      <div className="max-h-[75dvh] overflow-y-auto px-6 py-5">{open && children}</div>
    </dialog>
  );
}

export function Notice({ kind, children }: { kind: "error" | "ok"; children: React.ReactNode }) {
  return (
    <p role={kind === "error" ? "alert" : "status"} className={`text-sm ${kind === "error" ? "text-fault" : "text-ok"}`}>
      {children}
    </p>
  );
}
