"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useConfirm } from "@/components/Confirm";
import { can, useSession } from "@/components/Shell";
import { STATUS_LABEL, StatusBadge } from "@/components/RequestBits";
import { Button, Field, inputCls, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { when } from "@/lib/format";
import type {
  Integration,
  RequestStatus,
  RequestSyncCatalog,
  RequestSyncConfig,
  SyncLink,
  SyncPreview,
} from "@/lib/types";

const HERA_STATUSES = Object.keys(STATUS_LABEL) as RequestStatus[];

type Form = {
  enabled: boolean;
  interval_minutes: number;
  import_new: boolean;
  list_path: string;
  items_path: string;
  fields: Record<string, string>;
  filter_field: string;
  filter_values: string;
  status_in: { ext: string; hera: RequestStatus }[];
  status_out: Partial<Record<RequestStatus, string>>;
  push_method: "PATCH" | "PUT" | "POST";
  push_path: string;
  push_body: string;
};

const EMPTY: Form = {
  enabled: true, interval_minutes: 5, import_new: true, list_path: "", items_path: "",
  fields: { id: "id", status: "status" }, filter_field: "", filter_values: "",
  status_in: [{ ext: "", hera: "received" }], status_out: {},
  push_method: "PATCH", push_path: "", push_body: JSON.stringify({ status: "{{status}}" }, null, 2),
};

function fromConfig(c: RequestSyncConfig): Form {
  return {
    enabled: c.enabled, interval_minutes: c.interval_minutes, import_new: c.import_new, list_path: c.list_path,
    items_path: c.items_path ?? "", fields: c.fields, filter_field: c.filter_field ?? "",
    filter_values: c.filter_values.join(", "),
    status_in: Object.entries(c.status_in).map(([ext, hera]) => ({ ext, hera })),
    status_out: c.status_out, push_method: c.push_method, push_path: c.push_path,
    push_body: JSON.stringify(c.push_body, null, 2),
  };
}

function toPayload(f: Form) {
  let body: unknown;
  try {
    body = JSON.parse(f.push_body);
  } catch {
    throw new Error("El cuerpo del envío no es JSON válido");
  }
  return {
    enabled: f.enabled, interval_minutes: Number(f.interval_minutes), import_new: f.import_new,
    list_path: f.list_path.trim(), items_path: f.items_path.trim() || null,
    fields: Object.fromEntries(Object.entries(f.fields).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v)),
    filter_field: f.filter_field.trim() || null,
    filter_values: f.filter_field.trim() ? f.filter_values.split(",").map((s) => s.trim()).filter(Boolean) : [],
    status_in: Object.fromEntries(f.status_in.filter((r) => r.ext.trim()).map((r) => [r.ext.trim(), r.hera])),
    status_out: Object.fromEntries(Object.entries(f.status_out).filter(([, v]) => v && v.trim()).map(([k, v]) => [k, v!.trim()])),
    push_method: f.push_method, push_path: f.push_path.trim(), push_body: body,
  };
}

const clean = (m: string) => m.replace(/^[^:]*:\s*/, "").replace(/^Value error,\s*/, "");

export default function RequestSyncPage() {
  const { id } = useParams<{ id: string }>();
  const session = useSession();
  const confirm = useConfirm();
  const [conn, setConn] = useState<Integration | null>(null);
  const [catalog, setCatalog] = useState<RequestSyncCatalog | null>(null);
  const [cfg, setCfg] = useState<RequestSyncConfig | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [links, setLinks] = useState<SyncLink[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [preview, setPreview] = useState<SyncPreview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => { (async () => {
    try {
      const [conns, cat] = await Promise.all([
        api<Integration[]>("/integrations/connections"),
        api<RequestSyncCatalog>("/integrations/request-sync/catalog"),
      ]);
      setConn(conns.find((c) => c.id === id) ?? null);
      setCatalog(cat);
      try {
        const c = await api<RequestSyncConfig>(`/integrations/connections/${id}/request-sync`);
        setCfg(c);
        setForm(fromConfig(c));
        setLinks(await api<SyncLink[]>(`/integrations/connections/${id}/request-sync/links`));
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        setCfg(null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo cargar");
    }
    setLoaded(true);
  })(); }, [id]);
  useEffect(load, [load]);

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function act(name: string, fn: () => Promise<void>) {
    setBusy(name);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: clean(e instanceof Error ? e.message : "Error") });
    }
    setBusy(null);
  }

  const save = () => act("save", async () => {
    const c = await api<RequestSyncConfig>(`/integrations/connections/${id}/request-sync`, { method: "PUT", json: toPayload(form) });
    setCfg(c);
    setMsg({ ok: true, text: "Guardado. HERA consultará la herramienta cada " + c.interval_minutes + " min." });
  });
  const test = () => act("preview", async () => {
    const p = await api<SyncPreview>(`/integrations/connections/${id}/request-sync/preview`, { json: toPayload(form) });
    setPreview(p);
    if (p.unmapped_status.length) {
      setForm((f) => ({
        ...f,
        status_in: [...f.status_in.filter((r) => r.ext.trim()),
          ...p.unmapped_status.filter((s) => !f.status_in.some((r) => r.ext === s)).map((s) => ({ ext: s, hera: "received" as RequestStatus }))],
      }));
    }
  });
  const run = () => act("run", async () => {
    const r = await api<{ ok: boolean; detail: string; config: RequestSyncConfig }>(`/integrations/connections/${id}/request-sync/run`, { method: "POST" });
    setCfg(r.config);
    setLinks(await api<SyncLink[]>(`/integrations/connections/${id}/request-sync/links`));
    if (!r.ok) setMsg({ ok: false, text: r.detail });
  });
  const retry = () => act("retry", async () => {
    setCfg(await api<RequestSyncConfig>(`/integrations/connections/${id}/request-sync/retry`, { method: "POST" }));
    await run();
  });
  const stop = () => act("stop", async () => {
    if (!(await confirm({ title: "¿Dejar de sincronizar?", body: "Las solicitudes ya importadas siguen en HERA, pero dejarán de actualizarse en la herramienta.", action: "Dejar de sincronizar" }))) return;
    await api(`/integrations/connections/${id}/request-sync`, { method: "DELETE" });
    setCfg(null);
    setLinks([]);
    setForm(EMPTY);
    setMsg({ ok: true, text: "La sincronización se retiró de esta conexión." });
  });

  if (!can(session, "integrations:manage")) return <Notice kind="error">Su rol no administra integraciones.</Notice>;
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!loaded || !catalog) return <p className="text-pla-dim" aria-busy="true">Cargando…</p>;
  if (!conn) return <Notice kind="error">Conexión no encontrada.</Notice>;
  if (conn.kind !== "http_api") return <Notice kind="error">La sincronización de solicitudes usa conexiones de API REST.</Notice>;

  return (
    <div className="max-w-5xl">
      <Link href="/integraciones" className="link-underline text-sm text-pla-dim hover:text-pla">Integraciones</Link>
      <h1 className="h-cond mt-2 text-4xl">Solicitudes desde {conn.name}</h1>
      <p className="mt-1 max-w-2xl text-pla-dim">
        HERA lee las solicitudes de impresión 3D de <code className="text-sm">{conn.base_url}</code> cada cierto tiempo y, cuando
        su estado cambia en HERA, se lo envía a la herramienta. HERA manda en las fases de producción; desde la herramienta solo
        se acepta cancelar algo que aún no se está produciendo.
      </p>

      {!catalog.scheduler && (
        <p className="mt-4 max-w-2xl rounded-[4px] border border-pause/40 px-4 py-3 text-sm text-pause">
          La consulta automática aún no está programada en el servidor. Mientras tanto use «Sincronizar ahora»; los cambios
          hechos en HERA sí se envían al momento.
        </p>
      )}

      {cfg && <StatusStrip cfg={cfg} busy={busy} onRun={run} onRetry={retry} />}
      {msg && <div className="mt-4"><Notice kind={msg.ok ? "ok" : "error"}>{msg.text}</Notice></div>}

      <div className="mt-8 grid gap-10 [&>*]:min-w-0">
        <section aria-labelledby="lectura">
          <h2 id="lectura" className="h-cond text-2xl">Lectura</h2>
          <div className="mt-3 grid gap-4 sm:grid-cols-[9rem_1fr_1fr]">
            <Field label="Cada (minutos)">
              <input type="number" min={1} max={1440} value={form.interval_minutes}
                onChange={(e) => set("interval_minutes", Number(e.target.value))} className={inputCls} />
            </Field>
            <Field label="Ruta de la lista" hint={`Relativa a la URL base. Ej.: pedidos?estado=abierto`}>
              <input value={form.list_path} onChange={(e) => set("list_path", e.target.value)} className={inputCls} placeholder="pedidos" />
            </Field>
            <Field label="Dónde está la lista en la respuesta" hint="Vacío si la respuesta ya es una lista. Ej.: data.items">
              <input value={form.items_path} onChange={(e) => set("items_path", e.target.value)} className={inputCls} placeholder="data.items" />
            </Field>
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="Campo que indica el tipo de trabajo" hint="Para traer solo lo de impresión 3D. Vacío: se trae todo.">
              <input value={form.filter_field} onChange={(e) => set("filter_field", e.target.value)} className={inputCls} placeholder="tipo" />
            </Field>
            <Field label="Valores que son impresión 3D" hint="Separados por comas">
              <input value={form.filter_values} onChange={(e) => set("filter_values", e.target.value)} className={inputCls}
                placeholder="impresion_3d, 3d" disabled={!form.filter_field.trim()} />
            </Field>
          </div>
          <label className="mt-4 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.import_new} onChange={(e) => set("import_new", e.target.checked)} />
            Crear en HERA las solicitudes nuevas que aparezcan en la herramienta
          </label>
        </section>

        <section aria-labelledby="campos">
          <h2 id="campos" className="h-cond text-2xl">Campos</h2>
          <p className="mt-1 text-sm text-pla-dim">Nombre del campo en cada registro de la herramienta. Use puntos para entrar en objetos: <code>cliente.nombre</code>.</p>
          <div className="mt-3 grid gap-x-4 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(catalog.fields).map(([k, label]) => (
              <Field key={k} label={`${label}${k === "id" || k === "status" ? " *" : ""}`}>
                <input value={form.fields[k] ?? ""} onChange={(e) => set("fields", { ...form.fields, [k]: e.target.value })}
                  className={inputCls} required={k === "id" || k === "status"} />
              </Field>
            ))}
          </div>
        </section>

        <section aria-labelledby="entrada" className="grid gap-8 lg:grid-cols-2">
          <div>
            <h2 id="entrada" className="h-cond text-2xl">Estados que llegan</h2>
            <p className="mt-1 text-sm text-pla-dim">Cómo leer el estado de la herramienta. «Probar lectura» agrega los que falten.</p>
            <ul className="mt-3 grid gap-2">
              {form.status_in.map((row, i) => (
                <li key={i} className="grid grid-cols-[1fr_1fr_auto] items-center gap-2">
                  <input aria-label="Valor en la herramienta" value={row.ext} placeholder="en_proceso"
                    onChange={(e) => set("status_in", form.status_in.map((r, j) => j === i ? { ...r, ext: e.target.value } : r))}
                    className={`${inputCls} !mt-0`} />
                  <select aria-label="Estado en HERA" value={row.hera}
                    onChange={(e) => set("status_in", form.status_in.map((r, j) => j === i ? { ...r, hera: e.target.value as RequestStatus } : r))}
                    className={`${inputCls} !mt-0`}>
                    {HERA_STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                  </select>
                  <button type="button" aria-label="Quitar" onClick={() => set("status_in", form.status_in.filter((_, j) => j !== i))}
                    className="px-2 text-xl leading-none text-plum-400 hover:text-fault">×</button>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => set("status_in", [...form.status_in, { ext: "", hera: "received" }])}
              className="link-underline mt-2 text-sm text-accent">Agregar valor</button>
          </div>
          <div>
            <h2 className="h-cond text-2xl">Estados que se envían</h2>
            <p className="mt-1 text-sm text-pla-dim">Qué valor recibe la herramienta en cada fase de HERA. Vacío: esa fase no se envía.</p>
            <ul className="mt-3 grid gap-2">
              {HERA_STATUSES.map((s) => (
                <li key={s} className="grid grid-cols-[9.5rem_1fr] items-center gap-2">
                  <span className="text-sm">{STATUS_LABEL[s]}</span>
                  <input aria-label={`Valor para ${STATUS_LABEL[s]}`} value={form.status_out[s] ?? ""}
                    onChange={(e) => set("status_out", { ...form.status_out, [s]: e.target.value })}
                    className={`${inputCls} !mt-0`} />
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section aria-labelledby="envio">
          <h2 id="envio" className="h-cond text-2xl">Envío del estado</h2>
          <div className="mt-3 grid gap-4 sm:grid-cols-[8rem_1fr]">
            <Field label="Método">
              <select value={form.push_method} onChange={(e) => set("push_method", e.target.value as Form["push_method"])} className={inputCls}>
                {["PATCH", "PUT", "POST"].map((m) => <option key={m}>{m}</option>)}
              </select>
            </Field>
            <Field label="Ruta" hint="{id} se reemplaza por el identificador de la solicitud en la herramienta">
              <input value={form.push_path} onChange={(e) => set("push_path", e.target.value)} className={inputCls} placeholder="pedidos/{id}" />
            </Field>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_18rem]">
            <Field label="Cuerpo (JSON)">
              <textarea rows={6} value={form.push_body} onChange={(e) => set("push_body", e.target.value)}
                className={`${inputCls} font-mono text-xs`} spellCheck={false} />
            </Field>
            <dl className="text-sm">
              <dt className="text-pla-dim">Marcadores disponibles</dt>
              {Object.entries(catalog.placeholders).map(([k, v]) => (
                <dd key={k} className="mt-1.5"><code className="text-accent">{`{{${k}}}`}</code> <span className="text-pla-dim">{v}</span></dd>
              ))}
            </dl>
          </div>
        </section>

        <div className="flex flex-wrap items-center gap-3 border-t border-plum-800 pt-6">
          <Button variant="primary" onClick={save} disabled={busy !== null}>{busy === "save" ? "Guardando…" : cfg ? "Guardar cambios" : "Activar sincronización"}</Button>
          <Button onClick={test} disabled={busy !== null}>{busy === "preview" ? "Leyendo…" : "Probar lectura"}</Button>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} /> Activa
          </label>
          {cfg && <Button variant="danger" onClick={stop} disabled={busy !== null} className="ml-auto">Dejar de sincronizar</Button>}
        </div>

        {preview && <PreviewTable p={preview} />}
        {cfg && <LinksTable links={links} />}
      </div>
    </div>
  );
}

function StatusStrip({ cfg, busy, onRun, onRetry }: { cfg: RequestSyncConfig; busy: string | null; onRun: () => void; onRetry: () => void }) {
  const c = cfg.last_counts;
  return (
    <div className="mt-6 grid gap-4 rounded-[6px] border border-plum-700 bg-plum-900 p-5 sm:grid-cols-[1fr_auto] sm:items-center">
      <div>
        <p className="text-sm">
          {cfg.last_run_at === null ? <span className="text-plum-400">Aún no se ha ejecutado</span>
            : <span className={cfg.last_ok ? "text-ok" : "text-fault"}>{cfg.last_detail}</span>}
          {cfg.last_run_at && <span className="text-xs text-plum-400"> · {when(cfg.last_run_at)}</span>}
        </p>
        <p className="mt-1 text-sm text-pla-dim">
          {cfg.enabled ? `Cada ${cfg.interval_minutes} min` : "Pausada"} · {cfg.linked} vinculadas
          {c ? ` · última: ${c.imported ?? 0} nuevas, ${c.pushed ?? 0} estados enviados` : ""}
          {cfg.pending > 0 && <span className="text-pause"> · {cfg.pending} envíos pendientes</span>}
          {cfg.failing > 0 && <span className="text-fault"> ({cfg.failing} agotaron reintentos)</span>}
        </p>
      </div>
      <div className="flex gap-2">
        {cfg.failing > 0 && <Button onClick={onRetry} disabled={busy !== null}>Reintentar envíos</Button>}
        <Button variant="primary" onClick={onRun} disabled={busy !== null}>{busy === "run" ? "Sincronizando…" : "Sincronizar ahora"}</Button>
      </div>
    </div>
  );
}

function PreviewTable({ p }: { p: SyncPreview }) {
  return (
    <section aria-labelledby="vista">
      <h2 id="vista" className="h-cond text-2xl">Vista previa</h2>
      <Notice kind={p.ok ? "ok" : "error"}>{p.detail}</Notice>
      {p.unmapped_status.length > 0 && (
        <p className="mt-1 text-sm text-pause">Estados sin traducir (se agregaron arriba como «Recibida»; revíselos): {p.unmapped_status.join(", ")}</p>
      )}
      {p.items.length > 0 && (
        <div className="mt-3 relative overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead><tr className="text-left text-pla-dim">
              {["Id", "Título", "Cant.", "Color", "Estado allá", "En HERA", "Pide"].map((h) => <th key={h} className="py-1 pr-3 font-normal">{h}</th>)}
            </tr></thead>
            <tbody>
              {p.items.map((it, i) => (
                <tr key={i} className="border-t border-plum-800">
                  <td className="py-1.5 pr-3"><code>{it.external_id ?? "—"}</code></td>
                  <td className="pr-3">{it.title ?? <span className="text-plum-400">sin título</span>}</td>
                  <td className="pr-3">{it.quantity ?? 1}</td>
                  <td className="pr-3">{it.color ?? "—"}</td>
                  <td className="pr-3">{it.status ?? "—"}</td>
                  <td className="pr-3">{it.hera_status ? STATUS_LABEL[it.hera_status as RequestStatus] : <span className="text-pause">sin traducir</span>}</td>
                  <td>{it.requester ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-2 text-xs text-plum-400">La vista previa no guarda nada ni envía estados.</p>
    </section>
  );
}

function LinksTable({ links }: { links: SyncLink[] }) {
  return (
    <section aria-labelledby="vinculadas">
      <h2 id="vinculadas" className="h-cond text-2xl">Solicitudes vinculadas</h2>
      {links.length === 0 ? <p className="mt-2 text-pla-dim">Todavía no hay solicitudes vinculadas. Use «Sincronizar ahora» para traer las primeras.</p> : (
        <div className="mt-3 relative overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead><tr className="text-left text-pla-dim">
              {["Solicitud", "En HERA", "Id allá", "Estado allá", "Envío"].map((h) => <th key={h} className="py-1 pr-3 font-normal">{h}</th>)}
            </tr></thead>
            <tbody>
              {links.map((l) => (
                <tr key={l.request_id} className="border-t border-plum-800 align-top">
                  <td className="py-2 pr-3">
                    <Link href={`/solicitudes/${l.request_id}`} className="link-underline">{l.code}</Link>
                    <span className="block text-xs text-pla-dim">{l.title}</span>
                  </td>
                  <td className="py-2 pr-3"><StatusBadge status={l.status} /></td>
                  <td className="py-2 pr-3"><code>{l.external_id}</code></td>
                  <td className="py-2 pr-3">{l.external_status ?? "—"}</td>
                  <td className="py-2">
                    {l.push_pending
                      ? <span className={l.last_error ? "text-fault" : "text-pause"}>{l.last_error ?? "Pendiente"}</span>
                      : <span className="text-ok">Al día{l.last_pushed_at ? ` · ${when(l.last_pushed_at)}` : ""}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
