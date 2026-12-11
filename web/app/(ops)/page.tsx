"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import PrinterFigure from "@/components/PrinterFigure";
import { can, useSession } from "@/components/Shell";
import { api } from "@/lib/api";
import { grams, kg, rd, stateOf, when } from "@/lib/format";
import type { Dashboard, Printer } from "@/lib/types";

export default function Panel() {
  const session = useSession();
  const [data, setData] = useState<Dashboard | null>(null);
  const [printers, setPrinters] = useState<Printer[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () => {
      api<Dashboard>("/dashboard").then(setData).catch((e) => setError(e.message));
      if (can(session, "printers:view")) api<Printer[]>("/printers").then(setPrinters).catch(() => setPrinters([]));
    };
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [session]);

  if (error) return <p role="alert" className="text-fault">{error}</p>;
  if (!data) return <p className="text-pla-dim" aria-busy="true">Cargando el estado del departamento…</p>;

  const m = data.materials;
  const maxMat = Math.max(1, ...m.by_material.map((x) => Number(x.remaining_g)));
  const last30 = data.economics.last_30_days;

  return (
    <div className="max-w-6xl space-y-10">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="h-cond text-4xl">Estado del departamento</h1>
        <p className="text-sm text-plum-400">Actualizado {when(data.generated_at)}</p>
      </header>

      {printers && (
        <section aria-labelledby="maq">
          <div className="flex items-baseline justify-between">
            <h2 id="maq" className="h-cond text-xl">Máquinas</h2>
            <Link href="/impresoras" className="text-sm text-pla-dim underline-offset-4 hover:underline">Ver centro de impresoras</Link>
          </div>
          {printers.length === 0 ? (
            <p className="mt-3 text-pla-dim">No hay impresoras registradas. Regístrelas en el centro de impresoras.</p>
          ) : (
            <ul className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
              {printers.map((p) => {
                const st = stateOf(p.display_state);
                const pr = p.last_snapshot?.progress;
                return (
                  <li key={p.id} className="border-t border-plum-700 pt-3">
                    <PrinterFigure printer={p} />
                    <p className="mt-2 font-semibold">{p.name}</p>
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
          <dl className="mt-4 grid grid-cols-3 gap-4 border-y border-plum-700 py-4">
            <div>
              <dt className="text-sm text-pla-dim">Disponible para nuevos trabajos</dt>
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
          <p className="mt-4 text-sm text-plum-400">
            Trabajos, solicitudes y costo por proyecto se calcularán cuando exista la cola de producción (fase 2).
          </p>
        </section>
      </div>

      <section aria-labelledby="act">
        <h2 id="act" className="h-cond text-xl">Actividad reciente</h2>
        {data.activity.length === 0 ? (
          <p className="mt-3 text-pla-dim">Sin actividad registrada.</p>
        ) : (
          <ol className="mt-3 divide-y divide-plum-800">
            {data.activity.map((a) => (
              <li key={a.id} className="grid grid-cols-[8.5rem_1fr] gap-4 py-2 text-sm">
                <time className="text-plum-400" dateTime={a.at}>{when(a.at)}</time>
                <span>{a.summary}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
