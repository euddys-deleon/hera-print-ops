"use client";

import Link from "next/link";
import { useCallback } from "react";
import MachineVisual, { photoFor } from "@/components/MachineVisual";
import { LayerGauge, STATUS_LABEL } from "@/components/RequestBits";
import { useSeason } from "@/components/Season";
import { can, useSession } from "@/components/Shell";
import { Loading, StaleNotice } from "@/components/ui";
import { api } from "@/lib/api";
import { grams, kg, rd, stateOf, when } from "@/lib/format";
import { usePoll } from "@/lib/poll";
import { seasonGreeting } from "@/lib/season";
import type { Dashboard, Printer } from "@/lib/types";

export default function Panel() {
  const session = useSession();
  const season = useSeason();
  const seePrinters = can(session, "printers:view");
  const load = useCallback(async () => {
    const [data, printers] = await Promise.all([
      api<Dashboard>("/dashboard"), seePrinters ? api<Printer[]>("/printers") : Promise.resolve(null)]);
    return { data, printers };
  }, [seePrinters]);
  const { data: view, error, reload } = usePoll(load);

  if (!view) return <Loading text="Cargando el estado del departamento…" error={error} onRetry={reload} />;

  const { data, printers } = view;
  const q = data.requests;
  const m = data.materials;
  const maxMat = Math.max(1, ...m.by_material.map((x) => Number(x.remaining_g)));
  const last30 = data.economics.last_30_days;

  return (
    <div className="max-w-6xl space-y-10">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="h-cond text-4xl">Estado del departamento</h1>
          {season && <p className="mt-1 text-[var(--season-warm)]">{seasonGreeting(new Date())}</p>}
        </div>
        <p className="text-sm text-plum-400">Actualizado {when(data.generated_at)}</p>
      </header>
      <StaleNotice error={error} onRetry={reload} />

      {q.available && (
        <section aria-labelledby="cola">
          <div className="flex items-baseline justify-between gap-3">
            <h2 id="cola" className="h-cond text-xl">Cola de producción</h2>
            <Link href="/cola" className="py-1 text-sm text-pla-dim underline-offset-4 hover:underline">Abrir la cola</Link>
          </div>
          <dl className="mt-3 grid grid-cols-2 border-y border-plum-700 sm:grid-cols-4">
            {([["Por decidir", q.to_decide, "text-service"], ["En cola", q.queued, "text-pause"], ["En producción", q.in_production, "text-accent"],
              ["Para entregar", q.ready, "text-ok"]] as const).map(([k, v, tone]) => (
              <div key={k} className="flex items-baseline justify-between gap-3 py-3 pr-5 sm:block sm:py-4">
                <dt className="text-sm text-pla-dim">{k}</dt>
                <dd className={`h-cond text-4xl tabular-nums ${v ? tone : "text-plum-500"}`}>{v}</dd>
              </div>
            ))}
          </dl>
          {q.late > 0 && (
            <p className="mt-3 text-sm text-fault">{q.late === 1 ? "1 solicitud pasó la fecha en que la necesitaban." : `${q.late} solicitudes pasaron la fecha en que las necesitaban.`}</p>
          )}
          {q.running.length > 0 && (
            <ul className="mt-4 grid gap-x-8 gap-y-1 md:grid-cols-2">
              {q.running.map((r) => (
                <li key={r.id}>
                  <Link href={`/solicitudes/${r.id}`} className="-mx-2 flex items-center gap-4 rounded-[4px] px-2 py-2 hover:bg-plum-850">
                    <LayerGauge pct={r.progress_pct} size="sm" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{r.title}</span>
                      <span className="block truncate text-sm text-pla-dim">{r.printer_name ?? "Sin máquina asignada"}</span>
                    </span>
                    <span className="text-right text-sm text-pla-dim">
                      {r.status === "printing" ? <span className="h-cond block text-2xl tabular-nums text-pla">{r.progress_pct}%</span> : STATUS_LABEL[r.status]}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {printers && (
        <section aria-labelledby="maq">
          <div className="flex items-baseline justify-between">
            <h2 id="maq" className="h-cond text-xl">Máquinas</h2>
            <Link href="/impresoras" className="py-1 text-sm text-pla-dim underline-offset-4 hover:underline">Ver centro de impresoras</Link>
          </div>
          {printers.length === 0 ? (
            <p className="mt-3 text-pla-dim">No hay impresoras registradas. Regístrelas en el centro de impresoras.</p>
          ) : (
            <ul className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
              {printers.map((p) => {
                const st = stateOf(p.display_state);
                const pr = p.last_snapshot?.progress;
                return (
                  <li key={p.id} className="min-w-0">
                    <Link href={`/impresoras/${p.id}`} className="group block">
                      {/* Misma altura para todas: las fotos tienen proporciones muy distintas. */}
                      <span className="flex h-40 items-end border-b border-plum-700 pb-2 md:h-44">
                        <span className="block w-full" style={{ maxWidth: maxWidthOf(p) }}><MachineVisual printer={p} /></span>
                      </span>
                      <span className="mt-2 block truncate font-semibold group-hover:text-accent">{p.name}</span>
                    </Link>
                    <p className={`text-sm ${st.tone.split(" ")[0]}`}>
                      {st.label}
                      {p.display_state === "printing" && pr != null && ` · ${Math.round(pr * 100)} %`}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}

      <div className="grid gap-10 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="mat">
          <h2 id="mat" className="h-cond text-xl">Materiales</h2>
          <dl className="mt-4 grid grid-cols-2 gap-4 border-y sm:grid-cols-3 border-plum-700 py-4">
            <div>
              <dt className="text-sm text-pla-dim">Disponible</dt>
              <dd className="h-cond mt-1 text-3xl text-pla">{kg(m.available_g)}</dd>
            </div>
            <div>
              <dt className="text-sm text-pla-dim">Reservado</dt>
              <dd className="h-cond mt-1 text-3xl text-pla-dim">{kg(m.reserved_g)}</dd>
            </div>
            <div>
              <dt className="text-sm text-pla-dim">En existencia · {m.spools_active} bobinas</dt>
              <dd className="h-cond mt-1 text-3xl text-pla-dim">{kg(m.remaining_g)}</dd>
            </div>
          </dl>
          {m.by_material.length === 0 ? (
            <p className="mt-4 text-pla-dim">Todavía no hay bobinas registradas.</p>
          ) : (
            <ul className="mt-5 space-y-3">
              {m.by_material.map((x) => (
                <li key={x.code} className="grid grid-cols-[4.5rem_1fr_6rem] items-center gap-3">
                  <span className="font-semibold">{x.code}</span>
                  <span className="h-2 bg-plum-800" aria-hidden="true">
                    <span className={`block h-2 ${x.below_minimum ? "bg-fault" : "bg-pla-dim"}`}
                      style={{ width: `${(Number(x.remaining_g) / maxMat) * 100}%` }} />
                  </span>
                  <span className="text-right text-sm">
                    {kg(x.remaining_g)}
                    {x.below_minimum && <span className="block text-xs text-fault">bajo el mínimo</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {m.low_spools.length > 0 && (
            <div className="mt-6">
              <h3 className="font-semibold text-pause">Bobinas por agotarse</h3>
              <ul className="mt-2 divide-y divide-plum-800">
                {m.low_spools.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2 text-sm">
                    <span className="size-3 rounded-full border border-plum-500" style={{ background: s.color_hex ?? undefined }} />
                    <span className="w-28">{s.code}</span>
                    <span className="flex-1 text-pla-dim">{s.material} {s.color_name}</span>
                    <span>{grams(s.remaining_g)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section aria-labelledby="eco">
          <h2 id="eco" className="h-cond text-xl">Costos</h2>
          <dl className="mt-4 space-y-4 border-y border-plum-700 py-4">
            <div className="flex justify-between gap-4">
              <dt className="text-pla-dim">Valor del inventario</dt>
              <dd className="font-semibold">{rd(data.economics.inventory_value)}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-pla-dim">Material consumido, 30 días</dt>
              <dd>{last30.consumption ? `${rd(last30.consumption.cost)} · ${grams(last30.consumption.grams)}` : "sin consumos"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-pla-dim">Pérdidas y desperdicio, 30 días</dt>
              <dd>
                {last30.loss || last30.waste
                  ? rd(Number(last30.loss?.cost ?? 0) + Number(last30.waste?.cost ?? 0))
                  : "sin registros"}
              </dd>
            </div>
          </dl>
          {can(session, "reports:view") && (
            <p className="mt-3 text-sm"><Link href="/informes" className="py-1 text-pla-dim underline-offset-4 hover:underline">Costo de lo entregado, en Informes</Link></p>
          )}
        </section>
      </div>

      <section aria-labelledby="act">
        <h2 id="act" className="h-cond text-xl">Actividad reciente</h2>
        {data.activity.length === 0 ? (
          <p className="mt-3 text-pla-dim">Sin actividad registrada.</p>
        ) : (
          <ol className="mt-3 divide-y divide-plum-800">
            {collapse(data.activity).map(({ a, times }) => (
              <li key={a.id} className="grid gap-x-4 py-2 text-sm sm:grid-cols-[9rem_1fr]">
                <time className="text-plum-400" dateTime={a.at}>{when(a.at)}</time>
                <span>{a.summary}{times > 1 && <span className="text-plum-400">, {times} veces</span>}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}

/** Junta entradas seguidas idénticas (p. ej. varios intentos de acceso fallidos). */
function collapse(rows: Dashboard["activity"]) {
  const out: { a: Dashboard["activity"][number]; times: number }[] = [];
  for (const a of rows) {
    const last = out.at(-1);
    if (last && last.a.summary === a.summary) last.times++;
    else out.push({ a, times: 1 });
  }
  return out;
}

/** Ancho con el que la foto de la máquina cabe en la altura común de la fila. */
function maxWidthOf(p: Printer): string {
  const photo = photoFor(p);
  return photo ? `${(9.5 * photo.w) / photo.h}rem` : "9rem";
}
