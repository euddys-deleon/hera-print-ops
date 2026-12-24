"use client";

import { useEffect, useState } from "react";
import { can, useSession } from "@/components/Shell";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { grams, rd } from "@/lib/format";
import type { ReportSummary } from "@/lib/types";

const PERIODS = [[7, "7 días"], [30, "30 días"], [90, "90 días"], [365, "1 año"]] as const;
// Dos series validadas para la superficie oscura (contraste, daltonismo y banda de luminosidad).
const C_CREATED = "#e0399a";
const C_DELIVERED = "#5b8fe0";

export default function Reports() {
  const session = useSession();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<ReportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ReportSummary>(`/reports/summary?days=${days}`).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message));
  }, [days]);

  if (!can(session, "reports:view")) return <Notice kind="error">Los informes son para producción y administración.</Notice>;

  const r = data?.requests;
  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Informes</h1>
          <p className="mt-1 text-pla-dim">Lo que pasó en el taller en el periodo, con datos registrados.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 rounded-[4px] border border-plum-700 p-1 text-sm" role="group" aria-label="Periodo">
            {PERIODS.map(([d, t]) => (
              <button key={d} onClick={() => setDays(d)} aria-pressed={days === d}
                className={`rounded-[3px] px-3 py-1.5 ${days === d ? "bg-plum-800 text-pla" : "text-pla-dim hover:text-pla"}`}>{t}</button>
            ))}
          </div>
          <a href={`/api/reports/requests.csv?days=${days}`} className="btn rounded-[4px] border border-plum-700 px-3 py-1.5 text-sm hover:border-plum-500">
            Descargar CSV
          </a>
        </div>
      </header>

      {error && <div className="mt-5"><Notice kind="error">{error}</Notice></div>}
      {!data || !r ? <p className="mt-8 text-pla-dim" aria-busy="true">Calculando…</p> : (
        <>
          <dl className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi k="Solicitudes recibidas" v={r.created} />
            <Kpi k="Entregadas" v={r.delivered} sub={`${r.pieces_delivered} piezas`} />
            <Kpi k="Tiempo medio de entrega" v={r.avg_lead_days != null ? `${r.avg_lead_days} d` : "—"} sub="de enviada a entregada" />
            <Kpi k="A tiempo" v={r.with_due_date ? `${Math.round((r.on_time / r.with_due_date) * 100)}%` : "—"}
              sub={r.with_due_date ? `${r.on_time} de ${r.with_due_date} con fecha pedida` : "ninguna tenía fecha"} />
          </dl>

          <section className="mt-8 rounded-[6px] border border-plum-700 p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <h2 className="font-semibold">Por semana</h2>
              <div className="flex gap-4 text-sm text-pla-dim">
                <span className="flex items-center gap-1.5"><i className="block h-2.5 w-2.5 rounded-[2px]" style={{ background: C_CREATED }} />Recibidas</span>
                <span className="flex items-center gap-1.5"><i className="block h-2.5 w-2.5 rounded-[2px]" style={{ background: C_DELIVERED }} />Entregadas</span>
              </div>
            </div>
            <WeekBars data={data.weekly} />
          </section>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <section className="rounded-[6px] border border-plum-700 p-5">
              <h2 className="font-semibold">Estado actual de lo recibido</h2>
              <HBars rows={r.by_status.map((s) => ({ name: s.label, count: s.count }))} />
              <p className="mt-3 text-sm text-pla-dim">
                Impresión 3D: {r.by_process.print_3d ?? 0} · Láser: {r.by_process.laser ?? 0}
              </p>
            </section>
            <section className="rounded-[6px] border border-plum-700 p-5">
              <h2 className="font-semibold">Lo más pedido</h2>
              <div className="grid gap-6 sm:grid-cols-2">
                <div><p className="mt-3 text-sm text-plum-400">Colores</p><HBars rows={r.top_colors} /></div>
                <div><p className="mt-3 text-sm text-plum-400">Materiales</p><HBars rows={r.top_materials} /></div>
              </div>
            </section>
          </div>

          {data.companies && data.companies.length > 0 && (
            <section className="mt-6 rounded-[6px] border border-plum-700 p-5">
              <h2 className="font-semibold">Por empresa <span className="text-xs font-normal text-plum-400">(privado)</span></h2>
              <div className="mt-3 relative overflow-x-auto">
                <table className="w-full min-w-[30rem] text-sm">
                  <thead className="text-left text-pla-dim"><tr><th className="py-2 font-normal">Empresa</th>
                    <th className="py-2 text-right font-normal">Recibidas</th><th className="py-2 text-right font-normal">Entregadas</th>
                    <th className="py-2 text-right font-normal">Piezas pedidas</th></tr></thead>
                  <tbody>
                    {data.companies.map((c) => (
                      <tr key={c.company} className="border-t border-plum-800">
                        <td className="py-2">{c.company}</td><td className="py-2 text-right tabular-nums">{c.created}</td>
                        <td className="py-2 text-right tabular-nums">{c.delivered}</td><td className="py-2 text-right tabular-nums">{c.pieces}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <div className="mt-6 grid gap-6 md:grid-cols-3">
            <section className="rounded-[6px] border border-plum-700 p-5">
              <h2 className="font-semibold">Filamento</h2>
              <p className="text-xs text-plum-400">Según el libro de inventario.</p>
              <dl className="mt-3 space-y-1.5 text-sm">
                <Row k="Consumido" v={grams(data.material_g.consumption)} />
                <Row k="Perdido (fallos)" v={grams(data.material_g.loss)} />
                <Row k="Desperdicio" v={grams(data.material_g.waste)} />
              </dl>
            </section>
            <section className="rounded-[6px] border border-plum-700 p-5">
              <h2 className="font-semibold">Mantenimiento</h2>
              <dl className="mt-3 space-y-1.5 text-sm">
                <Row k="Realizados" v={`${data.maintenance.done} (${data.maintenance.corrective} correctivos)`} />
                <Row k="Costo" v={rd(data.maintenance.cost)} />
                <Row k="Horas de parada" v={`${data.maintenance.downtime_hours} h`} />
                <Row k="Tareas vencidas hoy" v={<span className={data.maintenance.overdue ? "text-fault" : ""}>{data.maintenance.overdue}</span>} />
              </dl>
            </section>
            {data.costs && (
              <section className="rounded-[6px] border border-plum-700 p-5">
                <h2 className="font-semibold">Costo real de lo entregado</h2>
                <p className="h-cond mt-2 text-3xl tabular-nums">{rd(data.costs.delivered_actual_total)}</p>
                <p className="mt-1 text-xs text-plum-400">
                  Suma de {data.costs.with_actual} entrega{data.costs.with_actual === 1 ? "" : "s"} con datos reales.
                  {data.costs.without_actual ? ` ${data.costs.without_actual} sin datos completos no se incluyen.` : ""}
                </p>
              </section>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function Kpi({ k, v, sub }: { k: string; v: React.ReactNode; sub?: string }) {
  return (
    <div className="reveal rounded-[6px] border border-plum-700 bg-plum-900 p-4">
      <dt className="text-sm text-pla-dim">{k}</dt>
      <dd className="h-cond mt-1 text-4xl tabular-nums text-pla">{v}</dd>
      {sub && <dd className="text-xs text-plum-400">{sub}</dd>}
    </div>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-3"><dt className="text-pla-dim">{k}</dt><dd className="tabular-nums">{v}</dd></div>;
}

function HBars({ rows }: { rows: { name: string; count: number }[] }) {
  if (!rows.length) return <p className="mt-3 text-sm text-plum-400">Sin datos en el periodo.</p>;
  const max = Math.max(...rows.map((r) => r.count));
  return (
    <ul className="mt-3 space-y-2">
      {rows.map((r) => (
        <li key={r.name} className="grid grid-cols-[7.5rem_1fr_2rem] items-center gap-2 text-sm">
          <span className="truncate text-pla-dim">{r.name}</span>
          <span className="h-2 rounded-r-[4px] bg-accent-deep" style={{ width: `${Math.max(4, (r.count / max) * 100)}%` }} />
          <span className="text-right tabular-nums">{r.count}</span>
        </li>
      ))}
    </ul>
  );
}

function WeekBars({ data }: { data: ReportSummary["weekly"] }) {
  const [hover, setHover] = useState<number | null>(null);
  if (!data.length) return <p className="mt-4 text-sm text-plum-400">Sin movimiento en el periodo.</p>;
  const max = Math.max(1, ...data.flatMap((w) => [w.created, w.delivered]));
  const h = 160;
  const shown = data[hover ?? data.length - 1];
  return (
    <div className="mt-3">
      <p className="text-sm text-pla-dim"><span className="text-pla">{shown.week}</span>: {shown.created} recibidas, {shown.delivered} entregadas</p>
      <div className="mt-3 relative overflow-x-auto"><div className="min-w-fit">
      <div className="flex h-[160px] items-end gap-3 border-b border-plum-700" role="group" aria-label="Solicitudes por semana">
        {data.map((w, i) => (
          <button key={w.week} type="button" className="flex min-w-[2.5rem] flex-1 flex-col items-center rounded-t-[4px] hover:bg-plum-850"
            aria-label={`${w.week}: ${w.created} recibidas y ${w.delivered} entregadas`} onClick={() => setHover(i)}
            onFocus={() => setHover(i)} onBlur={() => setHover(null)} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <span className="flex h-[160px] w-full items-end justify-center gap-[2px]">
              <span className="w-3 rounded-t-[4px]" style={{ height: `${(w.created / max) * h}px`, background: C_CREATED }} />
              <span className="w-3 rounded-t-[4px]" style={{ height: `${(w.delivered / max) * h}px`, background: C_DELIVERED }} />
            </span>
          </button>
        ))}
      </div>
      <div className="mt-1 flex gap-3 text-[0.7rem] text-plum-400">
        {data.map((w) => <span key={w.week} className="min-w-[2.5rem] flex-1 text-center">{w.week.slice(5)}</span>)}
      </div>
      </div></div>
    </div>
  );
}
