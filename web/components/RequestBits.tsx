"use client";

import type { PrintRequest, RequestPriority, RequestStatus } from "@/lib/types";

export const STATUS_LABEL: Record<RequestStatus, string> = {
  received: "Recibida",
  reviewing: "En revisión",
  approved: "Aprobada",
  queued: "En cola",
  printing: "Imprimiendo",
  post_processing: "Acabado",
  ready: "Lista para entregar",
  delivered: "Entregada",
  rejected: "Rechazada",
  cancelled: "Cancelada",
};

export const STATUS_TONE: Record<RequestStatus, string> = {
  received: "text-pla-dim border-plum-500",
  reviewing: "text-service border-service/60",
  approved: "text-service border-service/60",
  queued: "text-pause border-pause/60",
  printing: "text-accent border-accent/70",
  post_processing: "text-accent-soft border-accent-soft/60",
  ready: "text-ok border-ok/60",
  delivered: "text-ok border-ok/60",
  rejected: "text-fault border-fault/60",
  cancelled: "text-plum-400 border-plum-500",
};

export const PRIORITY_LABEL: Record<RequestPriority, string> = {
  low: "Baja", normal: "Normal", high: "Alta", urgent: "Urgente",
};

export const PRIORITY_TONE: Record<RequestPriority, string> = {
  low: "text-plum-400", normal: "text-pla-dim", high: "text-pause", urgent: "text-fault",
};

// Fases que recorre una solicitud aceptada, en orden.
export const PHASES: RequestStatus[] = [
  "received", "reviewing", "approved", "queued", "printing", "post_processing", "ready", "delivered",
];

export function StatusBadge({ status }: { status: RequestStatus }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded-[3px] border px-2 py-0.5 text-xs ${STATUS_TONE[status]}`}>
      {STATUS_LABEL[status]}
    </span>
  );
}

/** Avance como capas de impresión que se apilan de abajo arriba. */
export function LayerGauge({ pct, size = "md" }: { pct: number | null; size?: "sm" | "md" | "lg" }) {
  const total = size === "lg" ? 22 : size === "md" ? 14 : 9;
  const filled = pct == null ? 0 : Math.round((pct / 100) * total);
  const dims = size === "lg" ? "h-40 w-28" : size === "md" ? "h-24 w-16" : "h-12 w-9";
  return (
    <div className={`layer-gauge relative flex ${dims} flex-col-reverse gap-[2px] rounded-[3px] border border-plum-700 bg-plum-950 p-[3px]`}
      role="img" aria-label={pct == null ? "Sin avance" : `${pct}% de avance`}>
      {Array.from({ length: total }, (_, i) => (
        <span key={i}
          className={`block flex-1 rounded-[1px] transition-colors duration-500 ${i < filled ? "layer-on" : "bg-plum-850"}`}
          style={i < filled ? { animationDelay: `${i * 35}ms` } : undefined} />
      ))}
    </div>
  );
}

export function PhaseTrack({ r }: { r: PrintRequest }) {
  if (r.status === "rejected" || r.status === "cancelled") {
    return (
      <p className="text-sm text-pla-dim">
        {STATUS_LABEL[r.status]}{r.status_note ? `: ${r.status_note}` : "."}
      </p>
    );
  }
  const at = PHASES.indexOf(r.status);
  return (
    <ol className="grid grid-cols-4 gap-x-2 gap-y-3 sm:grid-cols-8" aria-label="Fases">
      {PHASES.map((p, i) => {
        const state = i < at ? "done" : i === at ? "now" : "next";
        return (
          <li key={p} aria-current={state === "now" ? "step" : undefined} className="min-w-0">
            <span className={`block h-1.5 rounded-full ${
              state === "done" ? "bg-accent-deep" : state === "now" ? "phase-now bg-accent" : "bg-plum-800"}`} />
            <span className={`mt-1.5 block truncate text-[0.72rem] ${state === "now" ? "text-pla" : "text-plum-400"}`}>
              {STATUS_LABEL[p]}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function aheadText(n: number | null): string | null {
  if (n == null) return null;
  if (n === 0) return "Es la siguiente en la cola";
  return n === 1 ? "Hay 1 solicitud antes que la suya" : `Hay ${n} solicitudes antes que la suya`;
}

export function dims(r: Pick<PrintRequest, "width_mm" | "depth_mm" | "height_mm">): string | null {
  const v = [r.width_mm, r.depth_mm, r.height_mm].map((x) => (x == null ? "?" : String(Number(x))));
  return v.every((x) => x === "?") ? null : `${v.join(" × ")} mm`;
}

export const bytes = (n: number) => (n < 1_000_000 ? `${Math.max(1, Math.round(n / 1000))} KB` : `${(n / 1_000_000).toFixed(1)} MB`);

export const PROCESS_LABEL = { print_3d: "Impresión 3D", laser: "Láser" } as const;
export const LASER_LABEL = { cut: "corte", engrave: "grabado", both: "corte y grabado" } as const;

export function processText(r: Pick<PrintRequest, "process" | "laser_operation">): string {
  return r.process === "laser" ? `Láser · ${LASER_LABEL[r.laser_operation ?? "engrave"]}` : "Impresión 3D";
}
