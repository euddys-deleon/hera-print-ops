"use client";

import { useCallback, useEffect, useState } from "react";
import MachineVisual from "@/components/MachineVisual";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { CAP_STATE, CAPABILITY, CONNECTION, duration, grams, stateOf, when } from "@/lib/format";
import type { Printer, Spool } from "@/lib/types";

type Editing = { mode: "new" } | { mode: "edit"; printer: Printer } | null;

export default function Printers() {
  const session = useSession();
  const [printers, setPrinters] = useState<Printer[] | null>(null);
  const [editing, setEditing] = useState<Editing>(null);
  const [error, setError] = useState<string | null>(null);
  const [spoolColors, setSpoolColors] = useState<Record<string, string>>({});
  const manage = can(session, "printers:manage");
  const seeInventory = can(session, "inventory:view");

  const load = useCallback(() => {
    api<Printer[]>("/printers").then(setPrinters).catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    // Colores reales de las bobinas asignadas a cada canal (para pintar las capas).
    if (!seeInventory) return;
    api<Spool[]>("/spools")
      .then((ss) => setSpoolColors(Object.fromEntries(ss.filter((s) => s.color_hex).map((s) => [s.id, s.color_hex!]))))
      .catch(() => undefined);
  }, [seeInventory]);
  useEffect(load, [load]);

  if (error) return <Notice kind="error">{error}</Notice>;

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Centro de impresoras</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">
            Cada acción remota se habilita solo cuando se ha comprobado en esa máquina. Mientras tanto se muestra como “sin probar”.
          </p>
        </div>
        {manage && <Button variant="primary" onClick={() => setEditing({ mode: "new" })}>Registrar impresora</Button>}
      </header>

      {!printers ? (
        <p className="mt-8 text-pla-dim" aria-busy="true">Cargando impresoras…</p>
      ) : printers.length === 0 ? (
        <div className="mt-10 max-w-lg border-t border-plum-700 pt-6">
          <p className="h-cond text-2xl">Aún no hay impresoras</p>
          <p className="mt-2 text-pla-dim">
            Registre la Adventurer 5M Pro con su IP, número de serie y check code (pantalla de red de la impresora) y pruebe la conexión.
          </p>
        </div>
      ) : (
        <ul className="mt-8 grid gap-6 lg:grid-cols-2">
          {printers.map((p) => (
            <PrinterCard key={p.id} printer={p} spoolColors={spoolColors} onChange={load} onEdit={() => setEditing({ mode: "edit", printer: p })} />
          ))}
        </ul>
      )}

      <Modal open={editing !== null} onClose={() => setEditing(null)}
        title={editing?.mode === "edit" ? `Editar ${editing.printer.name}` : "Registrar impresora"}>
        {editing && (
          <PrinterForm printer={editing.mode === "edit" ? editing.printer : undefined}
            onDone={() => { setEditing(null); load(); }} />
        )}
      </Modal>
    </div>
  );
}

function PrinterCard({ printer: p, spoolColors, onChange, onEdit }:
  { printer: Printer; spoolColors: Record<string, string>; onChange: () => void; onEdit: () => void }) {
  const session = useSession();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const st = stateOf(p.display_state);
  const s = p.last_snapshot;
  const showJob = s && ["printing", "paused", "preparing", "finishing", "completed"].includes(p.display_state);
  const testable = p.connector === "flashforge_http" && can(session, "printers:test");

  async function test() {
    setBusy(true);
    setResult(null);
    try {
      const r = await api<{ ok: boolean; message: string }>(`/printers/${p.id}/test-connection`, { method: "POST" });
      setResult(r);
    } catch (e) {
      setResult({ ok: false, message: e instanceof Error ? e.message : "Error" });
    }
    setBusy(false);
    onChange();
  }

  async function deactivate() {
    if (!window.confirm(`¿Desactivar ${p.name}? Se conserva su historial.`)) return;
    await api(`/printers/${p.id}`, { method: "DELETE" }).catch(() => undefined);
    onChange();
  }

  return (
    <li className="grid gap-5 rounded-[6px] border border-plum-700 bg-plum-900 p-5 sm:grid-cols-[13rem_1fr]">
      <div className="mx-auto w-full max-w-[15rem] sm:max-w-none">
        <MachineVisual printer={p}
          channelColors={p.channels.map((c) => (c.spool_id ? spoolColors[c.spool_id] : undefined)).filter((c): c is string => !!c)} />
        <p className={`mt-3 inline-block rounded-[3px] border px-2 py-0.5 text-sm ${st.tone}`}>{st.label}</p>
      </div>
      <div className="min-w-0">
        <h2 className="h-cond text-2xl">{p.name}</h2>
        <p className="text-sm text-pla-dim">
          {p.manufacturer} {p.model}
          {p.color_channels > 1 && `, ${p.color_channels} canales`}
        </p>

        {showJob && s ? (
          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <dt className="text-pla-dim">Archivo</dt><dd className="truncate">{s.file_name ?? "—"}</dd>
            <dt className="text-pla-dim">Avance</dt>
            <dd>{s.progress != null ? `${Math.round(s.progress * 100)} %` : "—"}{s.layer != null && ` · capa ${s.layer}/${s.total_layers}`}</dd>
            <dt className="text-pla-dim">Transcurrido</dt><dd>{duration(s.elapsed_s)}</dd>
            <dt className="text-pla-dim">Restante</dt><dd>{s.remaining_s != null ? duration(s.remaining_s) : "no disponible en este estado"}</dd>
            <dt className="text-pla-dim">Material del archivo</dt><dd>{s.job_weight_estimate_g != null ? `${grams(s.job_weight_estimate_g)} (estimado)` : "—"}</dd>
          </dl>
        ) : null}

        {s && p.connection_status === "online" && (
          <p className="mt-3 text-sm text-pla-dim">
            Boquilla {s.nozzle_temp ?? "—"}/{s.nozzle_target ?? "—"} °C · Cama {s.bed_temp ?? "—"}/{s.bed_target ?? "—"} °C
            {s.chamber_temp != null && ` · Cámara ${s.chamber_temp} °C`}
          </p>
        )}

        <dl className="mt-4 space-y-1 text-sm">
          <div className="flex gap-2"><dt className="text-pla-dim">Conexión</dt>
            <dd className="min-w-0 break-words">{CONNECTION[p.connection_status] ?? p.connection_status}{p.ip_address && ` · ${p.ip_address}:${p.port ?? ""}`}</dd></div>
          {p.connector !== "manual" && (
            <div className="flex gap-2"><dt className="text-pla-dim">Última prueba</dt><dd>{when(p.last_checked_at)}{p.firmware_version && ` · firmware ${p.firmware_version}`}</dd></div>
          )}
        </dl>

        {p.capabilities.length > 0 && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-pla-dim hover:text-pla">
              Capacidades: {p.capabilities.filter((c) => c.state === "verified").length} de {p.capabilities.length} verificadas
            </summary>
            <ul className="mt-2 space-y-1">
              {p.capabilities.map((c) => (
                <li key={c.capability} className="flex justify-between gap-3">
                  <span>{CAPABILITY[c.capability] ?? c.capability}</span>
                  <span className={c.state === "verified" ? "text-ok" : c.state === "failed" ? "text-fault" : "text-plum-400"}>{CAP_STATE[c.state]}</span>
                </li>
              ))}
            </ul>
          </details>
        )}

        {result && <div className="mt-3"><Notice kind={result.ok ? "ok" : "error"}>{result.message}</Notice></div>}

        <div className="mt-4 flex flex-wrap gap-2">
          {testable && (
            <Button onClick={test} disabled={busy || !p.has_credentials || !p.ip_address}
              title={!p.has_credentials ? "Falta registrar serie y check code" : undefined}>
              {busy ? "Probando…" : "Probar conexión"}
            </Button>
          )}
          {can(session, "printers:manage") && (
            <>
              <Button onClick={onEdit}>Editar</Button>
              {p.operational_status !== "inactive" && <Button variant="danger" onClick={deactivate}>Desactivar</Button>}
            </>
          )}
        </div>
      </div>
    </li>
  );
}

function PrinterForm({ printer, onDone }: { printer?: Printer; onDone: () => void }) {
  const [connector, setConnector] = useState(printer?.connector ?? "flashforge_http");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const str = (k: string) => { const v = String(f.get(k) ?? "").trim(); return v === "" ? null : v; };
    const n = (k: string) => (str(k) === null ? null : Number(str(k)));
    const body: Record<string, unknown> = {
      name: str("name"), manufacturer: str("manufacturer"), model: str("model"),
      ip_address: str("ip_address"), port: n("port"), serial_number: str("serial_number"),
      build_x_mm: n("bx"), build_y_mm: n("by"), build_z_mm: n("bz"),
      color_channels: n("color_channels") ?? 1, has_camera: f.get("has_camera") === "on",
      compatible_materials: (str("materials") ?? "").split(",").map((x) => x.trim().toUpperCase()).filter(Boolean),
      commissioned_on: str("commissioned_on"), notes: str("notes"),
    };
    if (!printer) { body.kind = f.get("kind"); body.connector = connector; }
    if (str("check_code")) body.credentials = { serial_number: str("serial_number"), check_code: str("check_code") };
    if (printer) body.operational_status = f.get("operational_status");
    setBusy(true);
    setError(null);
    try {
      await api(printer ? `/printers/${printer.id}` : "/printers", { method: printer ? "PATCH" : "POST", json: body });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo guardar");
      setBusy(false);
    }
  }

  const remote = connector !== "manual";
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <Field label="Nombre"><input name="name" required defaultValue={printer?.name} className={inputCls} placeholder="AD5M Pro taller" /></Field>
      <Field label="Fabricante"><input name="manufacturer" required defaultValue={printer?.manufacturer ?? "Flashforge"} className={inputCls} /></Field>
      <Field label="Modelo"><input name="model" required defaultValue={printer?.model ?? "Adventurer 5M Pro"} className={inputCls} /></Field>
      {!printer && (
        <Field label="Tipo">
          <select name="kind" className={inputCls} defaultValue="fdm">
            <option value="fdm">Impresora 3D (FDM)</option>
            <option value="laser">Láser</option>
            <option value="resin">Resina</option>
            <option value="other">Otra</option>
          </select>
        </Field>
      )}
      {!printer && (
        <Field label="Conexión" className="sm:col-span-2"
          hint={connector === "manual" ? "Sin control remoto: los trabajos se registran a mano." : "API local en el puerto 8898. Documentación comunitaria; se verifica con la prueba de conexión."}>
          <select value={connector} onChange={(e) => setConnector(e.target.value as Printer["connector"])} className={inputCls}>
            <option value="flashforge_http">Flashforge en red local (5M, 5M Pro, AD5X; Creator 5 Pro por verificar)</option>
            <option value="manual">Manual, sin control remoto</option>
          </select>
        </Field>
      )}
      {remote && (
        <>
          <Field label="IP en la red local"><input name="ip_address" defaultValue={printer?.ip_address ?? ""} className={inputCls} placeholder="192.168.1.50" /></Field>
          <Field label="Puerto"><input name="port" type="number" defaultValue={printer?.port ?? 8898} className={inputCls} /></Field>
          <Field label="Número de serie"><input name="serial_number" defaultValue={printer?.serial_number ?? ""} className={inputCls} /></Field>
          <Field label="Check code" hint={printer?.has_credentials ? "Ya guardado. Escriba uno nuevo solo para reemplazarlo." : "Se guarda cifrado y nunca se vuelve a mostrar."}>
            <input name="check_code" type="password" autoComplete="off" className={inputCls} />
          </Field>
        </>
      )}
      <fieldset className="grid grid-cols-3 gap-3 sm:col-span-2">
        <legend className="text-sm text-pla-dim">Volumen de impresión (mm)</legend>
        <input name="bx" type="number" step="0.1" aria-label="X" placeholder="X" defaultValue={printer?.build_x_mm ?? ""} className={inputCls} />
        <input name="by" type="number" step="0.1" aria-label="Y" placeholder="Y" defaultValue={printer?.build_y_mm ?? ""} className={inputCls} />
        <input name="bz" type="number" step="0.1" aria-label="Z" placeholder="Z" defaultValue={printer?.build_z_mm ?? ""} className={inputCls} />
      </fieldset>
      <Field label="Canales de color"><input name="color_channels" type="number" min={1} max={16} defaultValue={printer?.color_channels ?? 1} className={inputCls} /></Field>
      <Field label="Materiales compatibles" hint="Separados por comas"><input name="materials" defaultValue={printer?.compatible_materials.join(", ")} className={inputCls} placeholder="PLA, PETG" /></Field>
      <Field label="Fecha de incorporación"><input name="commissioned_on" type="date" defaultValue={printer?.commissioned_on ?? ""} className={inputCls} /></Field>
      {printer && (
        <Field label="Estado operativo">
          <select name="operational_status" defaultValue={printer.operational_status} className={inputCls}>
            <option value="active">En servicio</option>
            <option value="maintenance">En mantenimiento</option>
            <option value="inactive">Desactivada</option>
          </select>
        </Field>
      )}
      <label className="flex items-center gap-2 self-end pb-2 text-sm">
        <input name="has_camera" type="checkbox" defaultChecked={printer?.has_camera ?? true} className="size-4 accent-[var(--color-accent)]" /> Tiene cámara
      </label>
      <Field label="Notas" className="sm:col-span-2"><textarea name="notes" rows={2} defaultValue={printer?.notes ?? ""} className={inputCls} /></Field>
      {error && <div className="sm:col-span-2"><Notice kind="error">{error}</Notice></div>}
      <div className="sm:col-span-2"><Button variant="primary" disabled={busy}>{busy ? "Guardando…" : printer ? "Guardar cambios" : "Registrar impresora"}</Button></div>
    </form>
  );
}
