"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useSession } from "@/components/Shell";
import SpoolRing from "@/components/SpoolRing";
import { Button, Empty, Field, inputCls, Loading, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { grams, MOVEMENT, rd, today, when } from "@/lib/format";
import type { MaterialType, Movement, Spool } from "@/lib/types";

interface Reservation { id: string; grams: string; status: string; reference_type: string | null; reference_id: string | null; note: string | null; created_at: string }

const STATUS: Record<Spool["status"], string> = { sealed: "Sellada", in_use: "En uso", empty: "Vacía", archived: "Archivada" };

export default function Inventory() {
  const session = useSession();
  const manage = can(session, "inventory:manage");
  const [spools, setSpools] = useState<Spool[] | null>(null);
  const [types, setTypes] = useState<MaterialType[]>([]);
  const [material, setMaterial] = useState("");
  const [lowOnly, setLowOnly] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newType, setNewType] = useState(false);
  const [open, setOpen] = useState<Spool | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const q = new URLSearchParams();
    if (material) q.set("material", material);
    if (lowOnly) q.set("low_only", "true");
    api<Spool[]>(`/spools?${q}`).then((s) => {
      setSpools(s);
      setError(null);
      setOpen((cur) => (cur ? s.find((x) => x.id === cur.id) ?? null : null));
    }).catch((e) => setError(e.message));
    api<MaterialType[]>("/material-types").then(setTypes).catch(() => undefined);
  }, [material, lowOnly]);
  useEffect(load, [load]);

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Inventario de filamento</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">Por bobina y en gramos. Cada cambio queda como movimiento; el peso restante no se edita a mano.</p>
        </div>
        <div className="flex gap-2">
          {can(session, "materials:manage") && <Button onClick={() => setNewType(true)}>Nuevo material</Button>}
          {manage && <Button variant="primary" onClick={() => setCreating(true)} disabled={types.length === 0}
            title={types.length === 0 ? "Primero cree un tipo de material" : undefined}>Registrar bobina</Button>}
        </div>
      </header>

      <div className="mt-6 flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-pla-dim">Material</span>
          <select value={material} onChange={(e) => setMaterial(e.target.value)} className="rounded-[4px] border border-plum-700 bg-plum-850 px-2 py-1.5">
            <option value="">Todos</option>
            {types.map((t) => <option key={t.id} value={t.code}>{t.code}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={lowOnly} onChange={(e) => setLowOnly(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Solo bobinas por agotarse
        </label>
      </div>

      {error && <div className="mt-4"><Notice kind="error">{error}</Notice></div>}
      {!spools ? (
        !error && <Loading text="Cargando inventario…" />
      ) : spools.length === 0 ? (
        material || lowOnly ? <p className="mt-10 text-pla-dim">Ninguna bobina coincide con el filtro.</p> : (
          <Empty title="Aún no hay bobinas"
            action={manage && types.length > 0 && <Button variant="primary" onClick={() => setCreating(true)}>Registrar la primera bobina</Button>}>
            {types.length === 0 ? "Primero cree un tipo de material (por ejemplo PLA) y después registre la bobina." : "Con su peso y su precio, HERA lleva el consumo y el costo por gramo."}
          </Empty>
        )
      ) : (
        <ul className="mt-6 divide-y divide-plum-800 border-y border-plum-700">
          {spools.map((s) => (
            <li key={s.id}>
              <button onClick={() => setOpen(s)} className="grid w-full grid-cols-[4rem_1fr] items-center gap-4 py-3 text-left hover:bg-plum-850 sm:grid-cols-[4rem_1.4fr_1fr_1fr_7rem]">
                <SpoolRing color={s.color_hex} initial={Number(s.initial_net_weight_g)} remaining={Number(s.remaining_g)} reserved={Number(s.reserved_g)}
                  label={`${s.code}: quedan ${s.remaining_g} de ${s.initial_net_weight_g} g`} />
                <span>
                  <span className="block font-semibold">{s.material_type.code} {s.color_name}</span>
                  <span className="text-sm text-pla-dim">{s.code} · {s.brand}{s.location && ` · ${s.location}`}</span>
                  <span className={`block text-sm sm:hidden ${s.is_low ? "text-pause" : ""}`}>{grams(s.available_g)} disponibles</span>
                </span>
                <span className="hidden sm:block">
                  <span className={`block ${s.is_low ? "text-pause" : ""}`}>{grams(s.available_g)} disponibles</span>
                  {Number(s.reserved_g) > 0 && <span className="text-sm text-pla-dim">{grams(s.reserved_g)} reservados</span>}
                </span>
                <span className="hidden text-sm text-pla-dim sm:block">{rd(s.cost_per_g)} por g<br />{rd(s.remaining_value)} en existencia</span>
                <span className="hidden text-sm text-pla-dim sm:block">{STATUS[s.status]}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <Modal open={creating} onClose={() => setCreating(false)} title="Registrar bobina">
        <SpoolForm types={types} onDone={() => { setCreating(false); load(); }} />
      </Modal>
      <Modal open={newType} onClose={() => setNewType(false)} title="Nuevo tipo de material">
        <MaterialForm onDone={() => { setNewType(false); load(); }} />
      </Modal>
      <Modal open={open !== null} onClose={() => setOpen(null)} title={open ? `${open.code} · ${open.material_type.code} ${open.color_name}` : ""}>
        {open && <SpoolDetail spool={open} manage={manage} onChange={load} />}
      </Modal>
    </div>
  );
}

function SpoolForm({ types, onDone }: { types: MaterialType[]; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const s = (k: string) => { const v = String(f.get(k) ?? "").trim(); return v === "" ? null : v; };
    try {
      await api("/spools", { json: {
        brand: s("brand"), material_type_id: Number(s("material_type_id")), color_name: s("color_name"),
        color_hex: s("color_hex"), initial_net_weight_g: s("initial"), empty_spool_weight_g: s("empty"),
        purchase_price: s("price"), purchased_on: s("purchased_on"), supplier: s("supplier"), location: s("location"),
        low_stock_threshold_g: s("threshold"), notes: s("notes"),
      } });
      onDone();
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo registrar"); }
  }
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <Field label="Material"><select name="material_type_id" required className={inputCls}>{types.map((t) => <option key={t.id} value={t.id}>{t.code}</option>)}</select></Field>
      <Field label="Marca"><input name="brand" required className={inputCls} /></Field>
      <Field label="Color"><input name="color_name" required className={inputCls} placeholder="Negro" /></Field>
      <Field label="Código de color"><input name="color_hex" type="color" defaultValue="#202020" className={`${inputCls} h-10 p-1`} /></Field>
      <Field label="Filamento neto inicial (g)"><input name="initial" type="number" step="0.1" min="1" required defaultValue={1000} className={inputCls} /></Field>
      <Field label="Bobina vacía (g)" hint="Permite conciliar pesando en báscula"><input name="empty" type="number" step="0.1" min="0" className={inputCls} /></Field>
      <Field label="Precio de compra (RD$)" hint="El costo por gramo se calcula de este precio"><input name="price" type="number" step="0.01" min="0" required className={inputCls} /></Field>
      <Field label="Fecha de compra"><input name="purchased_on" type="date" max={today()} className={inputCls} /></Field>
      <Field label="Proveedor"><input name="supplier" className={inputCls} /></Field>
      <Field label="Ubicación"><input name="location" className={inputCls} placeholder="Estante A2" /></Field>
      <Field label="Alerta por debajo de (g)" hint="Vacío: 100 g"><input name="threshold" type="number" min="0" className={inputCls} /></Field>
      <Field label="Observaciones" className="sm:col-span-2"><textarea name="notes" rows={2} className={inputCls} /></Field>
      {error && <div className="sm:col-span-2"><Notice kind="error">{error}</Notice></div>}
      <div className="sm:col-span-2"><Button variant="primary">Registrar bobina</Button></div>
    </form>
  );
}

function MaterialForm({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const min = String(f.get("min") ?? "").trim();
    try {
      await api("/material-types", { json: { code: f.get("code"), name: f.get("name"), min_stock_g: min || null } });
      onDone();
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo crear"); }
  }
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-3">
      <Field label="Código"><input name="code" required className={inputCls} placeholder="PETG-CF" /></Field>
      <Field label="Nombre"><input name="name" required className={inputCls} /></Field>
      <Field label="Existencia mínima (g)"><input name="min" type="number" min="0" className={inputCls} /></Field>
      {error && <div className="sm:col-span-3"><Notice kind="error">{error}</Notice></div>}
      <div className="sm:col-span-3"><Button variant="primary">Crear material</Button></div>
    </form>
  );
}

function SpoolDetail({ spool: s, manage, onChange }: { spool: Spool; manage: boolean; onChange: () => void }) {
  const [moves, setMoves] = useState<Movement[]>([]);
  const [res, setRes] = useState<Reservation[]>([]);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const load = useCallback(() => {
    api<Movement[]>(`/spools/${s.id}/movements`).then(setMoves).catch(() => undefined);
    api<Reservation[]>(`/reservations?spool_id=${s.id}&status=active`).then(setRes).catch(() => undefined);
  }, [s.id]);
  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>, ok: string, form?: HTMLFormElement) {
    setMsg(null);
    try { await fn(); setMsg({ kind: "ok", text: ok }); form?.reset(); load(); onChange(); }
    catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Error" }); }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-5">
        <SpoolRing size={96} color={s.color_hex} initial={Number(s.initial_net_weight_g)} remaining={Number(s.remaining_g)} reserved={Number(s.reserved_g)}
          label={`Quedan ${s.remaining_g} g`} />
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
          <dt className="text-pla-dim">Restante</dt><dd>{grams(s.remaining_g)} de {grams(s.initial_net_weight_g)}</dd>
          <dt className="text-pla-dim">Reservado</dt><dd>{grams(s.reserved_g)}</dd>
          <dt className="text-pla-dim">Disponible</dt><dd className="font-semibold">{grams(s.available_g)}</dd>
          <dt className="text-pla-dim">Costo</dt><dd>{rd(s.cost_per_g)} por g</dd>
        </dl>
      </div>

      {msg && <Notice kind={msg.kind}>{msg.text}</Notice>}

      {manage && (
        <div className="grid gap-6 sm:grid-cols-2">
          <form className="space-y-2" onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget); const form = e.currentTarget;
            run(() => api(`/spools/${s.id}/movements`, { json: { kind: f.get("kind"), grams: f.get("grams"), reason: f.get("reason") || null } }), "Movimiento registrado", form);
          }}>
            <h3 className="font-semibold">Registrar movimiento</h3>
            <Field label="Tipo"><select name="kind" className={inputCls}>
              <option value="consumption">Consumo</option><option value="waste">Desperdicio</option>
              <option value="loss">Pérdida</option><option value="recovery">Filamento recuperado</option>
              <option value="adjustment">Ajuste (con signo)</option>
            </select></Field>
            <Field label="Gramos"><input name="grams" type="number" step="0.01" min={-50000} max={50000} required className={inputCls} /></Field>
            <Field label="Motivo" hint="Obligatorio en ajustes"><input name="reason" maxLength={300} className={inputCls} /></Field>
            <Button>Registrar</Button>
          </form>
          <div className="space-y-6">
            <form className="space-y-2" onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget); const form = e.currentTarget;
              run(() => api("/reservations", { json: { spool_id: s.id, grams: f.get("grams"), note: f.get("note") || null, reference_type: "manual" } }), "Material reservado", form);
            }}>
              <h3 className="font-semibold">Reservar material</h3>
              <Field label="Gramos"><input name="grams" type="number" step="0.01" min="0.01" required className={inputCls} /></Field>
              <Field label="Para qué trabajo"><input name="note" maxLength={300} className={inputCls} /></Field>
              <Button>Reservar</Button>
            </form>
            {s.empty_spool_weight_g && (
              <form className="space-y-2" onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget); const form = e.currentTarget;
                run(() => api(`/spools/${s.id}/weigh`, { json: { gross_weight_g: f.get("gross") } }), "Existencia conciliada con la báscula", form);
              }}>
                <h3 className="font-semibold">Conciliar con báscula</h3>
                <Field label="Peso bruto (g)" hint={`La bobina vacía pesa ${s.empty_spool_weight_g} g`}><input name="gross" type="number" step="0.1" min="1" required className={inputCls} /></Field>
                <Button>Ajustar al peso medido</Button>
              </form>
            )}
          </div>
        </div>
      )}

      {res.length > 0 && (
        <section>
          <h3 className="font-semibold">Reservas activas</h3>
          <ul className="mt-2 divide-y divide-plum-800 text-sm">
            {res.map((r) => (
              <li key={r.id} className="flex flex-wrap items-end justify-between gap-3 py-3">
                <span className="self-center">{grams(r.grams)} · {r.note ?? r.reference_id ?? "sin referencia"}</span>
                {manage && (
                  // Consumir descuenta lo que se usó de verdad y cierra la reserva; liberar la devuelve sin gastar.
                  <form className="flex items-end gap-2" onSubmit={(e) => {
                    e.preventDefault();
                    const used = new FormData(e.currentTarget).get("used");
                    run(() => api(`/reservations/${r.id}/consume`, { json: { actual_grams: used } }), "Consumo registrado y reserva cerrada");
                  }}>
                    <Field label="Usado (g)" className="w-24"><input name="used" type="number" step="0.01" min="0.01" max={50000} required defaultValue={Number(r.grams)} className={inputCls} /></Field>
                    <Button>Consumir</Button>
                    <Button type="button" onClick={() => run(() => api(`/reservations/${r.id}/release`, { method: "POST" }), "Reserva liberada")}>Liberar</Button>
                  </form>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3 className="font-semibold">Historial</h3>
        <ol className="mt-2 divide-y divide-plum-800 text-sm">
          {moves.map((m) => (
            <li key={m.id} className="grid grid-cols-[1fr_auto] gap-x-3 py-2 sm:grid-cols-[8rem_6rem_5.5rem_1fr]">
              <time className="text-plum-400" dateTime={m.created_at}>{when(m.created_at)}</time>
              <span>{MOVEMENT[m.kind] ?? m.kind}</span>
              <span className={`text-right ${Number(m.quantity_g) < 0 ? "text-pause" : "text-ok"}`}>{Number(m.quantity_g) > 0 ? "+" : ""}{grams(m.quantity_g)}</span>
              <span className="truncate text-pla-dim">{m.reason}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
