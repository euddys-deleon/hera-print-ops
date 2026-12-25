"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { dims, LayerGauge, PRIORITY_LABEL, PRIORITY_TONE, processText, StatusBadge } from "@/components/RequestBits";
import { can, useSession } from "@/components/Shell";
import { Empty, Loading, StaleNotice } from "@/components/ui";
import { api } from "@/lib/api";
import { day, rd, today, when } from "@/lib/format";
import { usePoll } from "@/lib/poll";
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
  const [closed, setClosed] = useState(false);

  const load = useCallback(() => {
    const q = new URLSearchParams();
    if (closed) q.set("include_closed", "true");
    if (proc) q.set("process", proc);
    return api<PrintRequest[]>(`/requests/queue?${q}`);
  }, [closed, proc]);
  const { data: rows, error, reload } = usePoll(load);
  const now = today();

  const groups = [...GROUPS, ...(closed ? [{ title: "Cerradas", hint: "Las últimas entregadas, rechazadas o canceladas.", match: ["delivered", "rejected", "cancelled"] as RequestStatus[] }] : [])];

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
        <label className="flex min-h-9 items-center gap-2 text-sm text-pla-dim">
          <input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Mostrar cerradas
        </label>
      </header>

      <nav className="mt-5 flex gap-2 text-sm" aria-label="Tipo de trabajo">
        {([[null, "Todo", "/cola"], ["print_3d", "Impresión 3D", "/cola?proceso=3d"], ["laser", "Láser", "/cola?proceso=laser"]] as const).map(([v, t, href]) => (
          <Link key={t} href={href} aria-current={proc === v ? "page" : undefined}
            className={`rounded-[4px] border px-3 py-2 ${proc === v ? "border-accent text-pla" : "border-plum-700 text-pla-dim hover:text-pla"}`}>{t}</Link>
        ))}
      </nav>

      {!rows ? <Loading text="Cargando la cola…" error={error} onRetry={reload} /> : <StaleNotice error={error} onRetry={reload} />}
      {rows && rows.length === 0 && (
        <Empty title="La cola está vacía">Cuando alguien pida un trabajo aparecerá aquí para aprobarlo.</Empty>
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
                      <p className="line-clamp-2 sm:line-clamp-1">
                        <span className="font-medium text-pla">{r.title}</span> <span className="text-sm text-plum-400">{r.code}</span>
                      </p>
                      <p className="mt-0.5 truncate text-sm text-pla-dim">
                        {r.requester ? [r.requester.full_name, r.requester.job_title, r.requester.company].filter(Boolean).join(", ") : r.requester_name}
                      </p>
                      <p className="mt-0.5 text-xs text-plum-400">
                        {processText(r)} · {r.quantity} u. · {r.color}{dims(r) ? ` · ${dims(r)}` : ""}{r.files.length ? ` · ${r.files.length} archivo${r.files.length === 1 ? "" : "s"}` : ""} · {when(r.created_at)}
                      </p>
                    </div>
                    <div className="flex flex-col items-end gap-1 text-right">
                      <StatusBadge status={r.status} />
                      {r.priority !== "normal" && <span className={`text-xs ${PRIORITY_TONE[r.priority]}`}>Prioridad {PRIORITY_LABEL[r.priority].toLowerCase()}</span>}
                      {r.needed_by && !["delivered", "rejected", "cancelled"].includes(r.status) && (
                        <span className={`text-xs ${r.needed_by < now && r.status !== "ready" ? "text-fault" : "text-pla-dim"}`}>
                          {r.needed_by < now && r.status !== "ready" ? "Venció el" : "Para el"} {day(r.needed_by)}
                        </span>
                      )}
                      {manage && r.internal_priority ? (
                        <span className="text-xs text-accent">Interna {r.internal_priority > 0 ? "+" : ""}{r.internal_priority}</span>
                      ) : null}
                      {r.ahead != null && <span className="text-xs text-plum-400">{r.ahead === 0 ? "Siguiente" : `${r.ahead} antes`}</span>}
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
