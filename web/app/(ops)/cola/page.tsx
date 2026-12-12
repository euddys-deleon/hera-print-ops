"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { dims, LayerGauge, PRIORITY_LABEL, PRIORITY_TONE, processText, StatusBadge } from "@/components/RequestBits";
import { can, useSession } from "@/components/Shell";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { rd, when } from "@/lib/format";
import type { PrintRequest, RequestStatus } from "@/lib/types";

const GROUPS: { title: string; hint: string; match: RequestStatus[] }[] = [
  { title: "Por decidir", hint: "Nuevas o en revisión: aprobar, rechazar o subir de prioridad.", match: ["received", "reviewing"] },
  { title: "En cola", hint: "Aprobadas, en el orden en que se imprimirán.", match: ["approved", "queued"] },
  { title: "En producción", hint: "Imprimiéndose o en acabado.", match: ["printing", "post_processing"] },
  { title: "Para entregar", hint: "Terminadas; falta que las recojan.", match: ["ready"] },
];

export default function Queue() {
  const session = useSession();
  const manage = can(session, "requests:manage");
  const params = useSearchParams();
  const proc = params.get("proceso") === "laser" ? "laser" : params.get("proceso") === "3d" ? "print_3d" : null;
  const [rows, setRows] = useState<PrintRequest[] | null>(null);
  const [closed, setClosed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const q = new URLSearchParams();
    if (closed) q.set("include_closed", "true");
    if (proc) q.set("process", proc);
    const load = () => api<PrintRequest[]>(`/requests/queue?${q}`).then(setRows).catch((e) => setError(e.message));
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [closed, proc]);

  if (!can(session, "requests:work") && !manage) return <Notice kind="error">La cola solo la ve el equipo de producción.</Notice>;

  const groups = [...GROUPS, ...(closed ? [{ title: "Cerradas", hint: "Entregadas, rechazadas o canceladas.", match: ["delivered", "rejected", "cancelled"] as RequestStatus[] }] : [])];

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">{proc === "laser" ? "Trabajos de láser" : "Cola de producción"}</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">
            Todas las solicitudes en el orden real de trabajo.
            {manage ? " La prioridad interna y los datos de empresa y puesto solo los ve producción." : ""}
          </p>
        </div>
        <label className="flex items-center gap-2 text-sm text-pla-dim">
          <input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} className="accent-[var(--color-accent)]" />
          Mostrar cerradas
        </label>
      </header>

      <nav className="mt-5 flex gap-2 text-sm" aria-label="Tipo de trabajo">
        {([[null, "Todo", "/cola"], ["print_3d", "Impresión 3D", "/cola?proceso=3d"], ["laser", "Láser", "/cola?proceso=laser"]] as const).map(([v, t, href]) => (
          <Link key={t} href={href} aria-current={proc === v ? "page" : undefined}
            className={`rounded-[4px] border px-3 py-1.5 ${proc === v ? "border-accent text-pla" : "border-plum-700 text-pla-dim hover:text-pla"}`}>{t}</Link>
        ))}
      </nav>

      {error && <div className="mt-6"><Notice kind="error">{error}</Notice></div>}
      {!rows && !error && <p className="mt-8 text-pla-dim" aria-busy="true">Cargando la cola…</p>}
      {rows && rows.length === 0 && (
        <p className="reveal mt-10 rounded-[6px] border border-dashed border-plum-700 p-8 text-center text-pla-dim">
          No hay solicitudes abiertas. Cuando alguien pida una impresión aparecerá aquí.
        </p>
      )}

      {rows && groups.map((g) => {
        const list = rows.filter((r) => g.match.includes(r.status));
        if (!list.length) return null;
        return (
          <section key={g.title} className="mt-8">
            <div className="flex items-baseline gap-3">
              <h2 className="h-cond text-2xl">{g.title}</h2>
              <span className="text-sm text-plum-400">{list.length}</span>
            </div>
            <p className="text-sm text-pla-dim">{g.hint}</p>
            <ul className="mt-3 divide-y divide-plum-800 overflow-hidden rounded-[6px] border border-plum-700">
              {list.map((r) => (
                <li key={r.id}>
                  <Link href={`/solicitudes/${r.id}`} className="grid grid-cols-[auto_1fr_auto] items-center gap-4 bg-plum-900 px-4 py-3 transition-colors hover:bg-plum-850">
                    <LayerGauge pct={r.overall_pct} size="sm" />
                    <div className="min-w-0">
                      <p className="truncate">
                        <span className="text-plum-400">{r.code}</span> <span className="font-medium text-pla">{r.title}</span>
                      </p>
                      <p className="mt-0.5 truncate text-sm text-pla-dim">
                        {r.requester ? `${r.requester.full_name} · ${r.requester.job_title ?? "sin puesto"}, ${r.requester.company ?? "sin empresa"}` : r.requester_name}
                      </p>
                      <p className="mt-0.5 text-xs text-plum-400">
                        {processText(r)} · {r.quantity} u. · {r.color}{dims(r) ? ` · ${dims(r)}` : ""} · {r.files.length} archivo{r.files.length === 1 ? "" : "s"} · {when(r.created_at)}
                      </p>
                    </div>
                    <div className="flex flex-col items-end gap-1 text-right">
                      <StatusBadge status={r.status} />
                      <span className={`text-xs ${PRIORITY_TONE[r.priority]}`}>Pide: {PRIORITY_LABEL[r.priority]}</span>
                      {manage && r.internal_priority ? (
                        <span className="text-xs text-accent">Interna {r.internal_priority > 0 ? "+" : ""}{r.internal_priority}</span>
                      ) : null}
                      {r.ahead != null && <span className="text-xs text-plum-400">{r.ahead} antes</span>}
                      {r.cost?.estimated.total && <span className="text-xs text-pla-dim">Est. {rd(r.cost.estimated.total)}</span>}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
