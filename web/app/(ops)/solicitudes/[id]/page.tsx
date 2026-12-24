"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  aheadText, bytes, dims, LayerGauge, PhaseTrack, PRIORITY_LABEL, PRIORITY_TONE, processText, STATUS_LABEL, StatusBadge,
} from "@/components/RequestBits";
import { useConfirm } from "@/components/Confirm";
import CostPanel from "@/components/CostPanel";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Loading, Modal, Notice, StaleNotice } from "@/components/ui";
import { api } from "@/lib/api";
import { day, when } from "@/lib/format";
import { usePoll } from "@/lib/poll";
import type { Printer, PrintRequest, Project, RequestStatus } from "@/lib/types";

const NEXT: Partial<Record<RequestStatus, RequestStatus[]>> = {
  received: ["reviewing", "approved", "rejected"],
  reviewing: ["approved", "rejected"],
  approved: ["queued", "rejected"],
  queued: ["printing", "approved"],
  printing: ["post_processing", "queued"],
  post_processing: ["ready", "printing"],
  ready: ["delivered"],
};
const DECISION = new Set<RequestStatus>(["reviewing", "approved", "rejected"]);
const ACTION: Partial<Record<RequestStatus, string>> = {
  reviewing: "Pasar a revisión", approved: "Aprobar", rejected: "Rechazar", queued: "Poner en cola",
  printing: "Empezar a imprimir", post_processing: "Pasar a acabado", ready: "Marcar como lista", delivered: "Marcar como entregada",
};
const WAITING = new Set<RequestStatus>(["received", "reviewing", "approved", "queued"]);

export default function RequestDetail() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const session = useSession();
  const confirm = useConfirm();
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(params.get("enviada") ? "Solicitud enviada. Le iremos actualizando la fase aquí." : null);
  const uploadErr = params.get("fallo");

  const load = useCallback(() => api<PrintRequest>(`/requests/${id}`), [id]);
  const { data: r, error: stale, reload, replace: setR } = usePoll(load);

  if (!r) return <Loading text="Cargando la solicitud…" error={stale} onRetry={reload} />;

  const staff = can(session, "requests:work") || can(session, "requests:manage");
  const mine = r.is_mine;
  const ahead = aheadText(r.ahead);
  const size = dims(r);

  async function cancel() {
    if (!(await confirm({ title: "¿Cancelar esta solicitud?", body: "El taller dejará de prepararla. Si la necesita más adelante tendrá que pedirla de nuevo.", action: "Cancelar solicitud" }))) return;
    setError(null);
    try { setR(await api<PrintRequest>(`/requests/${id}/cancel`, { method: "POST" })); setFlash("Solicitud cancelada"); }
    catch (e) { setError(e instanceof Error ? e.message : "No se pudo cancelar"); }
  }

  return (
    <div className="max-w-5xl">
      <Link href={staff ? "/cola" : "/solicitudes"} className="link-underline inline-block py-1 text-sm text-pla-dim hover:text-accent">
        ← {staff ? "Cola de producción" : "Mis solicitudes"}
      </Link>

      <StaleNotice error={stale} onRetry={reload} />
      {error && <div className="mt-4"><Notice kind="error">{error}</Notice></div>}
      {flash && <div className="mt-4"><Notice kind="ok">{flash}</Notice></div>}
      {uploadErr && <div className="mt-4"><Notice kind="error">La solicitud se envió, pero un archivo no se subió: {uploadErr}. Puede añadirlo abajo.</Notice></div>}

      <section className="reveal mt-4 grid gap-6 rounded-[6px] border border-plum-700 bg-plum-900 p-5 sm:grid-cols-[auto_1fr] sm:p-7">
        <LayerGauge pct={r.overall_pct} size="lg" />
        <div className="min-w-0">
          <p className="text-sm text-plum-400">{r.code} · enviada {when(r.created_at)}{staff && r.requester_name ? ` · ${r.requester_name}` : ""}</p>
          <h1 className="h-cond mt-1 text-4xl">{r.title}</h1>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <StatusBadge status={r.status} />
            {r.overall_pct != null && <span className="h-cond text-3xl tabular-nums">{r.overall_pct}%</span>}
            {ahead && <span className="text-pla">{ahead}</span>}
          </div>
          {r.status_note && r.status !== "rejected" && <p className="mt-2 text-pla-dim">Nota del taller: {r.status_note}</p>}
          <div className="mt-6"><PhaseTrack r={r} /></div>
          <p className="mt-3 text-xs text-plum-400">
            El porcentaje indica la fase en la que va; durante la impresión incluye el avance que informa el taller.
          </p>
        </div>
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-6">
          <section className="rounded-[6px] border border-plum-700 p-5">
            <h2 className="font-semibold">Lo que se pidió</h2>
            {r.description && <p className="mt-2 whitespace-pre-wrap text-pla-dim">{r.description}</p>}
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
              <Item k="Tipo" v={processText(r)} />
              <Item k="Medidas" v={size ?? "Sin indicar"} />
              <Item k="Color" v={r.color} />
              <Item k="Material" v={r.material ?? "Lo decide el taller"} />
              <Item k="Cantidad" v={String(r.quantity)} />
              <Item k="Prioridad pedida" v={<span className={PRIORITY_TONE[r.priority]}>{PRIORITY_LABEL[r.priority]}</span>} />
              <Item k="Para" v={r.needed_by ? day(r.needed_by) : "Sin fecha"} />
              {r.printer_name && <Item k={r.process === "laser" ? "Máquina" : "Impresora"} v={r.printer_name} />}
              {r.project_name && <Item k="Proyecto" v={r.project_name} />}
            </dl>
          </section>

          <Files r={r} canAdd={(mine && (r.status === "received" || r.status === "reviewing")) || can(session, "requests:manage")}
            canRemove={(mine && r.status === "received") || can(session, "requests:manage")} onChange={reload} />

          {mine && WAITING.has(r.status) && (
            <Button variant="danger" onClick={cancel}>Cancelar solicitud</Button>
          )}
        </div>

        <aside className="space-y-6">
          {staff && <StaffPanel r={r} onChange={setR} />}
          {r.cost && <CostPanel r={r} onChange={setR} />}
          <section className="rounded-[6px] border border-plum-700 p-5">
            <h2 className="font-semibold">Historial</h2>
            <ol className="mt-3 space-y-3 border-l border-plum-700 pl-4">
              {[...r.events].reverse().map((e, i) => (
                <li key={i} className="relative">
                  <span className={`absolute -left-[1.32rem] top-1.5 h-2 w-2 rounded-full ${i === 0 ? "bg-accent" : "bg-plum-500"}`} />
                  <p className="text-sm">{STATUS_LABEL[e.status]}</p>
                  <p className="text-xs text-plum-400">{when(e.at)}</p>
                  {e.note && <p className="mt-0.5 text-sm text-pla-dim">{e.note}</p>}
                </li>
              ))}
            </ol>
          </section>
        </aside>
      </div>
    </div>
  );
}

function Item({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div>
      <dt className="text-plum-400">{k}</dt>
      <dd className="mt-0.5 text-pla">{v}</dd>
    </div>
  );
}

function Files({ r, canAdd, canRemove, onChange }: { r: PrintRequest; canAdd: boolean; canRemove: boolean; onChange: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();
  const base = `/api/requests/${r.id}/files`;

  async function upload(list: FileList | null) {
    if (!list?.length) return;
    setBusy(true); setError(null);
    try {
      for (const f of Array.from(list)) {
        await api(`/requests/${r.id}/files?filename=${encodeURIComponent(f.name)}`, {
          method: "POST", body: f, headers: { "content-type": "application/octet-stream" } });
      }
    } catch (e) { setError(e instanceof Error ? e.message : "No se pudo subir"); }
    setBusy(false);
    onChange();
  }

  async function remove(fid: string, name: string) {
    if (!(await confirm({ title: "¿Quitar este archivo?", body: name, action: "Quitar archivo" }))) return;
    try { await api(`/requests/${r.id}/files/${fid}`, { method: "DELETE" }); onChange(); }
    catch (e) { setError(e instanceof Error ? e.message : "No se pudo quitar"); }
  }

  if (!r.files.length && !canAdd) return null;
  return (
    <section className="rounded-[6px] border border-plum-700 p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-semibold">Imágenes y archivos</h2>
        {canAdd && (
          <>
            <Button onClick={() => input.current?.click()} disabled={busy}>{busy ? "Subiendo…" : "Añadir archivo"}</Button>
            <input ref={input} type="file" multiple className="sr-only" tabIndex={-1}
              accept=".png,.jpg,.jpeg,.webp,.pdf,.stl,.3mf,.obj,.step,.stp,.gcode,.svg,.dxf"
              onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
          </>
        )}
      </div>
      {error && <p role="alert" className="shake mt-2 text-sm text-fault">{error}</p>}
      {r.files.length === 0 ? (
        <p className="mt-2 text-sm text-pla-dim">Sin archivos. Una foto o el modelo 3D ayudan al taller a revisarla antes.</p>
      ) : (
        <ul className="mt-3 grid gap-3 sm:grid-cols-2">
          {r.files.map((f) => (
            <li key={f.id} className="flex items-center gap-3 rounded-[4px] border border-plum-800 p-2">
              {f.kind === "image"
                // eslint-disable-next-line @next/next/no-img-element
                ? <a href={`${base}/${f.id}`} target="_blank" rel="noopener"><img src={`${base}/${f.id}`} alt={f.filename} className="h-16 w-16 rounded-[3px] object-cover" /></a>
                : <span className="grid h-16 w-16 place-items-center rounded-[3px] bg-plum-850 text-xs uppercase text-plum-400">{f.filename.split(".").pop()}</span>}
              <span className="min-w-0 flex-1">
                <a href={`${base}/${f.id}`} className="link-underline block truncate text-sm" download={f.kind !== "image" ? f.filename : undefined}>{f.filename}</a>
                <span className="text-xs text-plum-400">{bytes(f.size)}</span>
              </span>
              {canRemove && (
                <button onClick={() => remove(f.id, f.filename)} className="grid size-10 shrink-0 place-items-center text-plum-400 hover:text-fault" aria-label={`Quitar ${f.filename}`}>✕</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function StaffPanel({ r, onChange }: { r: PrintRequest; onChange: (r: PrintRequest) => void }) {
  const session = useSession();
  const manage = can(session, "requests:manage");
  const [printers, setPrinters] = useState<Printer[]>([]);
  const [target, setTarget] = useState<RequestStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [draft, setDraft] = useState<number | null>(null);
  const progress = draft ?? r.progress_pct;

  const [projects, setProjects] = useState<Project[]>([]);
  useEffect(() => {
    if (can(session, "printers:view")) api<Printer[]>("/printers").then(setPrinters).catch(() => setPrinters([]));
    if (can(session, "requests:manage")) api<Project[]>("/projects").then((p) => setProjects(p.filter((x) => x.status === "active" || x.id === r.project_id))).catch(() => setProjects([]));
  }, [session, r.project_id]);

  async function setProject(project_id: string | null) {
    try { onChange(await api<PrintRequest>(`/requests/${r.id}/project`, { method: "PATCH", json: { project_id } })); }
    catch (err) { setError(err instanceof Error ? err.message : "No se pudo asignar el proyecto"); }
  }

  const options = (NEXT[r.status] ?? []).filter((s) => manage || !DECISION.has(s));

  async function move(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    try {
      onChange(await api<PrintRequest>(`/requests/${r.id}/status`, { json: {
        status: target, note: String(f.get("note") ?? "").trim() || null,
        printer_id: String(f.get("printer") ?? "") || null } }));
      setTarget(null);
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo cambiar la fase"); }
  }

  async function sendProgress() {
    try { onChange(await api<PrintRequest>(`/requests/${r.id}/progress`, { json: { progress_pct: progress } })); setDraft(null); }
    catch (err) { setError(err instanceof Error ? err.message : "No se pudo guardar el avance"); }
  }

  async function saveInternal(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      onChange(await api<PrintRequest>(`/requests/${r.id}/internal`, { method: "PATCH", json: {
        internal_priority: Number(f.get("internal_priority") ?? 0), internal_notes: String(f.get("internal_notes") ?? "") || null } }));
      setSaved(true); setTimeout(() => setSaved(false), 1600);
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo guardar"); }
  }

  return (
    <>
      {manage && r.requester && (
        <section className="rounded-[6px] border border-accent/50 bg-plum-900 p-5">
          <h2 className="font-semibold">Quién lo pide <span className="text-xs font-normal text-plum-400">(solo lo ve producción)</span></h2>
          {r.external ? (
            <dl className="mt-3 space-y-2 text-sm">
              <Item k="Persona" v={r.external.external_requester ?? "Sin indicar en la herramienta"} />
              <Item k="Origen" v={`${r.external.integration_name} · #${r.external.external_id}`} />
              <Item k="Estado allá" v={r.external.push_pending
                ? <span className={r.external.last_error ? "text-fault" : "text-pause"}>{r.external.last_error ?? "Envío pendiente"}</span>
                : <span className="text-ok">Al día con HERA</span>} />
            </dl>
          ) : (
          <dl className="mt-3 space-y-2 text-sm">
            <Item k="Persona" v={r.requester.full_name} />
            <Item k="Empresa" v={r.requester.company ?? "Sin indicar"} />
            <Item k="Puesto" v={r.requester.job_title ?? "Sin indicar"} />
            <Item k="Departamento" v={r.requester.department ?? "Sin indicar"} />
            <Item k="Correo" v={<a className="link-underline" href={`mailto:${r.requester.email}`}>{r.requester.email}</a>} />
          </dl>
          )}
          <form onSubmit={saveInternal} className="mt-4 space-y-3 border-t border-plum-800 pt-4">
            <Field label="Prioridad interna" hint="Más alta = antes en la cola. El solicitante no la ve.">
              <input name="internal_priority" type="number" min={-100} max={100} defaultValue={r.internal_priority ?? 0} className={inputCls} />
            </Field>
            <Field label="Notas internas">
              <textarea name="internal_notes" rows={3} maxLength={4000} defaultValue={r.internal_notes ?? ""} className={inputCls} />
            </Field>
            <Button type="submit">{saved ? "Guardado" : "Guardar"}</Button>
          </form>
          {projects.length > 0 && (
            <Field label="Proyecto" className="mt-4 border-t border-plum-800 pt-4">
              <select value={r.project_id ?? ""} onChange={(e) => setProject(e.target.value || null)} className={inputCls}>
                <option value="">Sin proyecto</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}{p.client ? ` (${p.client})` : ""}</option>)}
              </select>
            </Field>
          )}
        </section>
      )}

      <section className="rounded-[6px] border border-plum-700 p-5">
        <h2 className="font-semibold">Producción</h2>
        {error && <p role="alert" className="shake mt-2 text-sm text-fault">{error}</p>}
        {r.status === "printing" && (
          <div className="mt-3">
            <label className="text-sm text-pla-dim" htmlFor="avance">Avance de la impresión: {progress}%</label>
            <input id="avance" type="range" min={0} max={100} step={5} value={progress}
              onChange={(e) => setDraft(Number(e.target.value))} className="mt-1 w-full accent-[var(--color-accent)]" />
            <Button onClick={sendProgress} disabled={progress === r.progress_pct} className="mt-2">Informar avance</Button>
          </div>
        )}
        {options.length ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {options.map((s) => (
              <Button key={s} variant={s === "rejected" ? "danger" : s === options[0] ? "primary" : "quiet"} onClick={() => setTarget(s)}>
                {ACTION[s] ?? STATUS_LABEL[s]}
              </Button>
            ))}
          </div>
        ) : (
          <p className="mt-2 text-sm text-pla-dim">{r.status === "delivered" ? "Entregada. No quedan pasos." : "Sin pasos disponibles para su rol."}</p>
        )}
      </section>

      <Modal open={target != null} onClose={() => setTarget(null)} title={target ? ACTION[target] ?? "" : ""}>
        <form onSubmit={move} className="space-y-4">
          {target === "printing" && printers.length > 0 && (
            <Field label={r.process === "laser" ? "Máquina láser" : "Impresora"}>
              <select name="printer" className={inputCls} defaultValue="">
                <option value="">Sin asignar</option>
                {printers.filter((p) => (r.process === "laser") === (p.kind === "laser")).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
          )}
          <Field label={target === "rejected" ? "Motivo (lo verá el solicitante)" : "Nota para el solicitante (opcional)"}>
            <textarea name="note" rows={3} maxLength={500} required={target === "rejected"} className={inputCls} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={() => setTarget(null)}>Volver</Button>
            <Button type="submit" variant={target === "rejected" ? "danger" : "primary"}>Confirmar</Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
