"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { processText, StatusBadge } from "@/components/RequestBits";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { rd } from "@/lib/format";
import type { CostSettings, PrintRequest } from "@/lib/types";

export default function Costs() {
  const session = useSession();
  const [cfg, setCfg] = useState<CostSettings | null>(null);
  const [rows, setRows] = useState<PrintRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api<CostSettings>("/requests/cost-settings").then(setCfg).catch((e) => setError(e.message));
    api<PrintRequest[]>("/requests/queue?include_closed=true").then(setRows).catch(() => setRows([]));
  }, []);

  if (!can(session, "costs:manage")) return <Notice kind="error">Los costos solo los ve producción.</Notice>;

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const v = (k: string) => String(f.get(k) ?? "0").trim().replace(",", ".") || "0";
    try {
      setCfg(await api<CostSettings>("/requests/cost-settings", { method: "PUT", json: {
        machine_hour_rate: v("machine"), laser_hour_rate: v("laser"), labor_hour_rate: v("labor"), overhead_pct: v("overhead") } }));
      setSaved(true); setTimeout(() => setSaved(false), 1800);
      setRows(await api<PrintRequest[]>("/requests/queue?include_closed=true"));
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo guardar"); }
  }

  const live = (rows ?? []).filter((r) => r.status !== "rejected" && r.status !== "cancelled");
  const unset = cfg && [cfg.machine_hour_rate, cfg.labor_hour_rate].every((x) => Number(x) === 0);

  return (
    <div className="max-w-6xl">
      <h1 className="h-cond text-4xl">Costos</h1>
      <p className="mt-1 max-w-2xl text-pla-dim">
        Material (precio de la bobina por gramo) + horas de máquina + horas de trabajo + gastos generales.
        Si falta un dato, el total queda incompleto: HERA no lo rellena.
      </p>
      {error && <div className="mt-5"><Notice kind="error">{error}</Notice></div>}

      {cfg && (
        <form key={JSON.stringify(cfg)} onSubmit={save} className="mt-6 rounded-[6px] border border-plum-700 bg-plum-900 p-5">
          <h2 className="font-semibold">Tarifas</h2>
          {unset && <p className="mt-1 text-sm text-pause">Las tarifas están en cero: póngalas para que los costos tengan sentido.</p>}
          <div className="mt-3 grid gap-4 sm:grid-cols-4">
            <Field label="Hora de impresora 3D (RD$)" hint="Desgaste y energía."><input name="machine" inputMode="decimal" defaultValue={cfg.machine_hour_rate} className={inputCls} /></Field>
            <Field label="Hora de láser (RD$)"><input name="laser" inputMode="decimal" defaultValue={cfg.laser_hour_rate} className={inputCls} /></Field>
            <Field label="Hora de trabajo (RD$)" hint="Preparación y acabado."><input name="labor" inputMode="decimal" defaultValue={cfg.labor_hour_rate} className={inputCls} /></Field>
            <Field label="Gastos generales (%)"><input name="overhead" inputMode="decimal" defaultValue={cfg.overhead_pct} className={inputCls} /></Field>
          </div>
          <Button type="submit" variant="primary" className="mt-4">{saved ? "Tarifas guardadas" : "Guardar tarifas"}</Button>
        </form>
      )}

      <h2 className="h-cond mt-10 text-2xl">Por solicitud</h2>
      <p className="text-sm text-pla-dim">Los datos de cada una se completan en su ficha, en el bloque «Costo».</p>
      {!rows ? <p className="mt-3 text-pla-dim" aria-busy="true">Cargando…</p> : live.length === 0 ? (
        <p className="mt-3 text-pla-dim">Todavía no hay solicitudes.</p>
      ) : (
        <div className="mt-3 relative overflow-x-auto rounded-[6px] border border-plum-700">
          <table className="w-full min-w-[48rem] text-sm">
            <thead className="bg-plum-900 text-left text-pla-dim">
              <tr><th className="px-4 py-2.5 font-normal">Solicitud</th><th className="px-4 py-2.5 font-normal">Estado</th>
                <th className="px-4 py-2.5 text-right font-normal">Estimado</th><th className="px-4 py-2.5 text-right font-normal">Real</th>
                <th className="px-4 py-2.5 font-normal">Falta</th></tr>
            </thead>
            <tbody>
              {live.map((r) => {
                const c = r.cost;
                const miss = c ? [...new Set([...c.estimated.missing.map((m) => `est.: ${m}`)])] : [];
                return (
                  <tr key={r.id} className="border-t border-plum-800">
                    <td className="px-4 py-2.5">
                      <Link href={`/solicitudes/${r.id}`} className="link-underline inline-block py-1">{r.code} {r.title}</Link>
                      <span className="block text-xs text-plum-400">{processText(r)} · {r.quantity} u. · {r.requester_name}</span>
                    </td>
                    <td className="px-4 py-2.5"><StatusBadge status={r.status} /></td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{c?.estimated.total ? rd(c.estimated.total) : "—"}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{c?.actual.total ? rd(c.actual.total) : "—"}</td>
                    <td className="max-w-[16rem] px-4 py-2.5 text-xs text-plum-400">{miss.length ? miss.join("; ") : "Completo"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
