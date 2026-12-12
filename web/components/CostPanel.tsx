"use client";

import { useEffect, useState } from "react";
import { Button, Field, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { rd } from "@/lib/format";
import type { CostBreakdown, PrintRequest, Spool } from "@/lib/types";

const money = (v: string | null) => (v == null ? "—" : rd(v));

/** Costeo privado de una solicitud: lo estimado y lo real, con lo que falta para el total. */
export default function CostPanel({ r, onChange }: { r: PrintRequest; onChange: (r: PrintRequest) => void }) {
  const [spools, setSpools] = useState<Spool[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const c = r.cost;
  const laser = r.process === "laser";

  useEffect(() => {
    if (!laser) api<Spool[]>("/spools").then(setSpools).catch(() => setSpools([]));
  }, [laser]);
  if (!c) return null;

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const v = (k: string) => { const x = String(f.get(k) ?? "").trim().replace(",", "."); return x === "" ? null : x; };
    setError(null);
    try {
      onChange(await api<PrintRequest>(`/requests/${r.id}/cost`, { method: "PATCH", json: {
        cost_spool_id: laser ? null : v("spool"),
        est_grams: laser ? null : v("est_grams"), est_machine_hours: v("est_mh"), est_labor_hours: v("est_lh"),
        actual_grams: laser ? null : v("act_grams"), actual_machine_hours: v("act_mh"), actual_labor_hours: v("act_lh"),
      } }));
      setSaved(true); setTimeout(() => setSaved(false), 1600);
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo guardar"); }
  }

  const num = "decimal";
  return (
    <section className="rounded-[6px] border border-plum-700 p-5">
      <h2 className="font-semibold">Costo <span className="text-xs font-normal text-plum-400">(solo producción)</span></h2>
      <p className="mt-1 text-xs text-plum-400">
        {laser ? "En láser se costean máquina y trabajo; la plancha no está en el inventario."
          : c.cost_per_gram ? `Material a ${rd(c.cost_per_gram)} por gramo (${c.cost_per_gram_source}).`
            : "Sin precio por gramo: elija una bobina o registre bobinas de este material."}
      </p>
      <form onSubmit={save} className="mt-3 space-y-3">
        {!laser && (
          <Field label="Bobina para el precio">
            <select name="spool" defaultValue={c.cost_spool_id ?? ""} className={inputCls}>
              <option value="">Promedio del material</option>
              {spools.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.material_type.name} {s.color_name}</option>)}
            </select>
          </Field>
        )}
        <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-x-2 gap-y-1 text-sm">
          <span />
          <span className="text-plum-400">Estimado</span>
          <span className="text-plum-400">Real</span>
          {!laser && <>
            <span className="text-pla-dim">Gramos</span>
            <input name="est_grams" inputMode={num} defaultValue={r.cost?.estimated.grams ?? ""} className={inputCls} aria-label="Gramos estimados" />
            <input name="act_grams" inputMode={num} defaultValue={r.cost?.actual.grams ?? ""} className={inputCls} aria-label="Gramos reales" />
          </>}
          <span className="text-pla-dim">Horas máquina</span>
          <input name="est_mh" inputMode={num} defaultValue={c.estimated.machine_hours ?? ""} className={inputCls} aria-label="Horas de máquina estimadas" />
          <input name="act_mh" inputMode={num} defaultValue={c.actual.machine_hours ?? ""} className={inputCls} aria-label="Horas de máquina reales" />
          <span className="text-pla-dim">Horas trabajo</span>
          <input name="est_lh" inputMode={num} defaultValue={c.estimated.labor_hours ?? ""} className={inputCls} aria-label="Horas de trabajo estimadas" />
          <input name="act_lh" inputMode={num} defaultValue={c.actual.labor_hours ?? ""} className={inputCls} aria-label="Horas de trabajo reales" />
        </div>
        {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
        <Button type="submit">{saved ? "Guardado" : "Guardar datos de costo"}</Button>
      </form>
      <div className="mt-4 grid grid-cols-2 gap-3 border-t border-plum-800 pt-4">
        <Totals title="Estimado" b={c.estimated} laser={laser} />
        <Totals title="Real" b={c.actual} laser={laser} />
      </div>
    </section>
  );
}

function Totals({ title, b, laser }: { title: string; b: CostBreakdown; laser: boolean }) {
  return (
    <div className="text-sm">
      <p className="text-plum-400">{title}</p>
      <p className="h-cond mt-0.5 text-2xl tabular-nums">{b.total ? rd(b.total) : "Incompleto"}</p>
      <dl className="mt-1 space-y-0.5 text-xs text-pla-dim">
        {!laser && <div className="flex justify-between"><dt>Material</dt><dd>{money(b.material)}</dd></div>}
        <div className="flex justify-between"><dt>Máquina</dt><dd>{money(b.machine)}</dd></div>
        <div className="flex justify-between"><dt>Trabajo</dt><dd>{money(b.labor)}</dd></div>
        <div className="flex justify-between"><dt>Gastos generales</dt><dd>{money(b.overhead)}</dd></div>
      </dl>
      {b.missing.length > 0 && <p className="mt-1 text-xs text-pause">Falta: {b.missing.join(", ")}</p>}
    </div>
  );
}
