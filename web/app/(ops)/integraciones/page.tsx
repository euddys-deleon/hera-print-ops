"use client";

import PasswordInput from "@/components/PasswordInput";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useConfirm } from "@/components/Confirm";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import type { ApiKey, Delivery, Integration, IntegrationCatalog } from "@/lib/types";

const KIND: Record<Integration["kind"], string> = {
  http_api: "API REST",
  mcp_server: "Servidor MCP",
  webhook: "Webhook (eventos)",
};

export default function Integrations() {
  const session = useSession();
  const [catalog, setCatalog] = useState<IntegrationCatalog | null>(null);
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [conns, setConns] = useState<Integration[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([
      api<IntegrationCatalog>("/integrations/catalog"),
      api<ApiKey[]>("/integrations/keys"),
      api<Integration[]>("/integrations/connections"),
    ])
      .then(([c, k, i]) => { setCatalog(c); setKeys(k); setConns(i); })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  if (!can(session, "integrations:manage"))
    return <Notice kind="error">Su rol no administra integraciones.</Notice>;
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!catalog || !keys || !conns) return <p className="text-pla-dim" aria-busy="true">Cargando integraciones…</p>;

  return (
    <div className="max-w-6xl">
      <header>
        <h1 className="h-cond text-4xl">Integraciones</h1>
        <p className="mt-1 max-w-2xl text-pla-dim">
          Otras herramientas pueden leer y operar HERA por API o MCP con una clave propia, y HERA puede llamar a otras
          herramientas o avisarles de lo que pasa. Cada acción externa queda en la auditoría con el nombre de la clave.
        </p>
      </header>

      <section className="mt-10" aria-labelledby="entrada">
        <h2 id="entrada" className="h-cond text-2xl">Herramientas que se conectan a HERA</h2>
        <div className="mt-4 grid gap-6 lg:grid-cols-[1.25fr_1fr]">
          <KeysPanel catalog={catalog} keys={keys} onChange={load} />
          <McpPanel catalog={catalog} />
        </div>
      </section>

      <section className="mt-12" aria-labelledby="salida">
        <h2 id="salida" className="h-cond text-2xl">HERA se conecta a otras herramientas</h2>
        <ConnectionsPanel catalog={catalog} conns={conns} onChange={load} />
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- claves

function KeysPanel({ catalog, keys, onChange }: { catalog: IntegrationCatalog; keys: ApiKey[]; onChange: () => void }) {
  const confirm = useConfirm();
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const label = (s: string) => catalog.scopes.find((x) => x.scope === s)?.label ?? s;

  async function revoke(k: ApiKey) {
    if (!(await confirm({ title: `¿Revocar la clave «${k.name}»?`, body: "Las herramientas que la usen dejarán de entrar de inmediato. No se puede deshacer; habría que crear otra.", action: "Revocar clave" }))) return;
    setError(null);
    // Si la revocación falla hay que verlo: la clave seguiría abriendo HERA.
    try { await api(`/integrations/keys/${k.id}/revoke`, { method: "POST" }); }
    catch (e) { setError(`La clave «${k.name}» sigue activa: ${e instanceof Error ? e.message : "no se pudo revocar"}`); }
    onChange();
  }

  return (
    <div className="rounded-[6px] border border-plum-700 bg-plum-900 p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-lg font-semibold">Claves de acceso</h3>
        <Button variant="primary" onClick={() => { setCreated(null); setCreating(true); }}>Crear clave</Button>
      </div>
      <p className="mt-1 text-sm text-pla-dim">Sirven para la API REST y para el servidor MCP. Nunca pueden crear usuarios, emitir claves ni mover impresoras.</p>
      {error && <div className="mt-3"><Notice kind="error">{error}</Notice></div>}
      {keys.length === 0 ? (
        <p className="mt-5 text-sm text-pla-dim">Aún no hay claves. Cree una por cada herramienta para poder revocarla por separado.</p>
      ) : (
        <ul className="mt-4 divide-y divide-plum-800">
          {keys.map((k) => {
            const expired = k.expires_at && new Date(k.expires_at) < new Date();
            const status = k.revoked_at ? "Revocada" : expired ? "Vencida" : "Activa";
            return (
              <li key={k.id} className="py-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-medium">{k.name} <code className="ml-1 text-xs text-plum-400">hera_{k.prefix}_…</code></p>
                  <span className={`text-sm ${status === "Activa" ? "text-ok" : "text-plum-400"}`}>{status}</span>
                </div>
                <p className="mt-1 text-sm text-pla-dim">{k.scopes.map(label).join(" · ")}</p>
                <p className="mt-1 text-xs text-plum-400">
                  Último uso: {k.last_used_at ? when(k.last_used_at) : "nunca"}
                  {k.expires_at && ` · vence ${when(k.expires_at)}`}
                </p>
                {status === "Activa" && <Button className="mt-2" variant="danger" onClick={() => revoke(k)}>Revocar</Button>}
              </li>
            );
          })}
        </ul>
      )}
      <Modal open={creating} onClose={() => { setCreating(false); setCreated(null); onChange(); }} title={created ? "Clave creada" : "Crear clave de acceso"}>
        {created ? <ShowOnce value={created} /> : <KeyForm catalog={catalog} onCreated={(k) => setCreated(k)} />}
      </Modal>
    </div>
  );
}

function KeyForm({ catalog, onCreated }: { catalog: IntegrationCatalog; onCreated: (key: string) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const days = String(f.get("days"));
    setBusy(true);
    setError(null);
    try {
      const r = await api<ApiKey & { key: string }>("/integrations/keys", {
        json: { name: f.get("name"), scopes: f.getAll("scopes"), expires_in_days: days === "never" ? null : Number(days) },
      });
      onCreated(r.key);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo crear la clave");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4">
      <Field label="Nombre de la herramienta" hint="Aparece en la auditoría junto a cada acción.">
        <input name="name" required minLength={2} maxLength={80} className={inputCls} placeholder="Asistente de producción" />
      </Field>
      <fieldset>
        <legend className="text-sm text-pla-dim">Qué puede hacer</legend>
        <div className="mt-2 space-y-2">
          {catalog.scopes.map((s) => (
            <label key={s.scope} className={`flex items-start gap-2 text-sm ${s.allowed_for_you ? "" : "opacity-50"}`}>
              <input type="checkbox" name="scopes" value={s.scope} disabled={!s.allowed_for_you}
                defaultChecked={s.scope.endsWith(":view") && s.allowed_for_you} className="mt-0.5 size-4 accent-[var(--color-accent)]" />
              <span>{s.label}<span className="ml-2 text-xs text-plum-400">{s.scope}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      <Field label="Vigencia">
        <select name="days" defaultValue="90" className={inputCls}>
          <option value="30">30 días</option>
          <option value="90">90 días</option>
          <option value="365">1 año</option>
          <option value="never">Sin vencimiento</option>
        </select>
      </Field>
      {error && <Notice kind="error">{error}</Notice>}
      <div><Button variant="primary" disabled={busy}>{busy ? "Creando…" : "Crear clave"}</Button></div>
    </form>
  );
}

function ShowOnce({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <p className="text-sm">Cópiela ahora: HERA solo guarda una huella y no podrá mostrarla otra vez.</p>
      <code className="mt-3 block break-all rounded-[4px] border border-accent/40 bg-plum-950 p-3 text-sm text-accent-soft">{value}</code>
      <Button className="mt-3" onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true))}>
        {copied ? "Copiada" : "Copiar clave"}
      </Button>
    </div>
  );
}

function McpPanel({ catalog }: { catalog: IntegrationCatalog }) {
  const config = JSON.stringify({ mcpServers: { hera: { type: "http", url: catalog.mcp.endpoint,
    headers: { Authorization: "Bearer hera_…" } } } }, null, 2);
  return (
    <div className="rounded-[6px] border border-plum-700 bg-plum-900 p-5">
      <h3 className="text-lg font-semibold">Servidor MCP de HERA</h3>
      <dl className="mt-3 space-y-1 text-sm">
        <div className="flex flex-wrap gap-2"><dt className="text-pla-dim">Dirección</dt><dd><code>{catalog.mcp.endpoint}</code></dd></div>
        <div className="flex flex-wrap gap-2"><dt className="text-pla-dim">Transporte</dt><dd>Streamable HTTP</dd></div>
        <div className="flex flex-wrap gap-2"><dt className="text-pla-dim">API REST</dt><dd><code>{catalog.rest.base}</code></dd></div>
      </dl>
      <p className="mt-4 text-sm text-pla-dim">Herramientas que verá el asistente (cada una exige el permiso de la clave):</p>
      <ul className="mt-2 space-y-1.5 text-sm">
        {catalog.mcp.tools.map((t) => (
          <li key={t.name} className="flex justify-between gap-3">
            <span><code className="text-accent-soft">{t.name}</code> <span className="text-pla-dim">{t.title}</span></span>
            <span className={t.read_only ? "text-plum-400" : "text-pause"}>{t.read_only ? "lectura" : "modifica"}</span>
          </li>
        ))}
      </ul>
      <details className="mt-4 text-sm">
        <summary className="cursor-pointer text-pla-dim hover:text-pla">Configuración para un cliente MCP</summary>
        <pre className="mt-2 relative overflow-x-auto rounded-[4px] bg-plum-950 p-3 text-xs">{config}</pre>
        <p className="mt-2 text-xs text-plum-400">Sustituya <code>hera_…</code> por la clave. Para la API REST use la misma cabecera.</p>
      </details>
    </div>
  );
}

// ---------------------------------------------------------------- conexiones salientes

function ConnectionsPanel({ catalog, conns, onChange }: { catalog: IntegrationCatalog; conns: Integration[]; onChange: () => void }) {
  const [creating, setCreating] = useState(false);
  const [calling, setCalling] = useState<Integration | null>(null);
  const [history, setHistory] = useState<Integration | null>(null);
  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="max-w-2xl text-sm text-pla-dim">
          Solo HTTPS hacia Internet. {catalog.outbound_allow_private
            ? "La red local está habilitada para herramientas internas."
            : "La red local está bloqueada; se habilita en el servidor con HERA_OUTBOUND_ALLOW_PRIVATE."} Nunca se permiten la propia máquina ni las direcciones de metadatos.
        </p>
        <Button variant="primary" onClick={() => setCreating(true)}>Nueva conexión</Button>
      </div>
      {conns.length === 0 ? (
        <p className="mt-6 max-w-lg text-pla-dim">
          Sin conexiones. Ejemplos: avisar a un flujo de n8n o Make cuando una bobina baja del mínimo, consultar un ERP, o usar las herramientas de otro servidor MCP.
        </p>
      ) : (
        <ul className="mt-5 grid gap-4 lg:grid-cols-2">
          {conns.map((c) => <ConnectionCard key={c.id} c={c} catalog={catalog} onChange={onChange}
            onCall={() => setCalling(c)} onHistory={() => setHistory(c)} />)}
        </ul>
      )}
      <Modal open={creating} onClose={() => setCreating(false)} title="Nueva conexión">
        <ConnectionForm catalog={catalog} onDone={() => { setCreating(false); onChange(); }} />
      </Modal>
      <Modal open={calling !== null} onClose={() => { setCalling(null); onChange(); }} title={calling ? `Llamar a ${calling.name}` : ""}>
        {calling && <CallForm c={calling} />}
      </Modal>
      <Modal open={history !== null} onClose={() => setHistory(null)} title={history ? `Historial de ${history.name}` : ""}>
        {history && <History c={history} />}
      </Modal>
    </div>
  );
}

function ConnectionCard({ c, catalog, onChange, onCall, onHistory }:
  { c: Integration; catalog: IntegrationCatalog; onChange: () => void; onCall: () => void; onHistory: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const confirm = useConfirm();
  const fail = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : "No se pudo completar" });
  const evLabel = (e: string) => catalog.events.find((x) => x.event === e)?.label ?? e;

  async function test() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ ok: boolean; detail: string }>(`/integrations/connections/${c.id}/test`, { method: "POST" });
      setMsg({ ok: r.ok, text: r.detail });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Error" });
    }
    setBusy(false);
    onChange();
  }
  async function toggle() {
    await api(`/integrations/connections/${c.id}`, { method: "PATCH", json: { enabled: !c.enabled } }).catch(fail);
    onChange();
  }
  async function remove() {
    if (!(await confirm({ title: `¿Eliminar la conexión «${c.name}»?`, body: "También se borra su historial de llamadas. No se puede deshacer.", action: "Eliminar conexión" }))) return;
    await api(`/integrations/connections/${c.id}`, { method: "DELETE" }).catch(fail);
    onChange();
  }

  return (
    <li className={`rounded-[6px] border border-plum-700 bg-plum-900 p-5 ${c.enabled ? "" : "opacity-60"}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="h-cond text-xl">{c.name}</h3>
        <span className="text-sm text-pla-dim">{KIND[c.kind]}{c.enabled ? "" : " · desactivada"}</span>
      </div>
      <p className="mt-1 truncate text-sm"><code>{c.base_url}</code></p>
      <p className="mt-2 text-sm">
        {c.last_test_at === null
          ? <span className="text-plum-400">Sin probar</span>
          : <span className={c.last_test_ok ? "text-ok" : "text-fault"}>{c.last_test_detail}</span>}
        {c.last_test_at && <span className="text-xs text-plum-400"> · {when(c.last_test_at)}</span>}
      </p>
      {c.kind === "webhook" && <p className="mt-2 text-sm text-pla-dim">Avisa de: {c.events.map(evLabel).join("; ")}</p>}
      {c.kind === "mcp_server" && c.tools_cache && (
        <p className="mt-2 text-sm text-pla-dim">{c.tools_cache.length} herramientas: {c.tools_cache.slice(0, 6).map((t) => t.name).join(", ")}{c.tools_cache.length > 6 && "…"}</p>
      )}
      {msg && <div className="mt-2"><Notice kind={msg.ok ? "ok" : "error"}>{msg.text}</Notice></div>}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={test} disabled={busy}>{busy ? "Probando…" : "Probar"}</Button>
        {c.kind !== "webhook" && <Button onClick={onCall} disabled={!c.enabled || (c.kind === "mcp_server" && !c.tools_cache)}
          title={c.kind === "mcp_server" && !c.tools_cache ? "Pruebe primero para descubrir sus herramientas" : undefined}>Llamar</Button>}
        {c.kind === "http_api" && <Link href={`/integraciones/${c.id}/solicitudes`}
          className="btn rounded-[4px] border border-plum-700 px-3.5 py-2 text-sm text-pla hover:border-plum-500 hover:bg-plum-850">Solicitudes 3D</Link>}
        <Button onClick={onHistory}>Historial</Button>
        <Button onClick={toggle}>{c.enabled ? "Desactivar" : "Activar"}</Button>
        <Button variant="danger" onClick={remove}>Eliminar</Button>
      </div>
    </li>
  );
}

function ConnectionForm({ catalog, onDone }: { catalog: IntegrationCatalog; onDone: () => void }) {
  const [kind, setKind] = useState<Integration["kind"]>("webhook");
  const [auth, setAuth] = useState<Integration["auth_type"]>("none");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const secret = String(f.get("secret") ?? "").trim();
    setBusy(true);
    setError(null);
    try {
      await api("/integrations/connections", { json: {
        name: f.get("name"), kind, base_url: f.get("base_url"),
        auth_type: kind === "webhook" ? "none" : auth,
        auth_header_name: auth === "header" ? f.get("header") : null,
        secret: secret || null, events: kind === "webhook" ? f.getAll("events") : [],
      } });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo guardar");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <Field label="Nombre"><input name="name" required minLength={2} className={inputCls} placeholder="Alertas n8n" /></Field>
      <Field label="Tipo">
        <select value={kind} onChange={(e) => setKind(e.target.value as Integration["kind"])} className={inputCls}>
          <option value="webhook">Webhook: HERA avisa de eventos</option>
          <option value="http_api">API REST: HERA hace llamadas</option>
          <option value="mcp_server">Servidor MCP: HERA usa sus herramientas</option>
        </select>
      </Field>
      <Field label={kind === "mcp_server" ? "Dirección del servidor MCP" : "URL"} className="sm:col-span-2"
        hint={kind === "mcp_server" ? "Transporte Streamable HTTP, p. ej. https://ejemplo.com/mcp" : undefined}>
        <input name="base_url" type="url" required className={inputCls} placeholder="https://" />
      </Field>
      {kind !== "webhook" && (
        <Field label="Autenticación">
          <select value={auth} onChange={(e) => setAuth(e.target.value as Integration["auth_type"])} className={inputCls}>
            <option value="none">Ninguna</option>
            <option value="bearer">Token Bearer</option>
            <option value="header">Cabecera personalizada</option>
          </select>
        </Field>
      )}
      {auth === "header" && kind !== "webhook" && (
        <Field label="Nombre de la cabecera"><input name="header" required pattern="[A-Za-z0-9-]+" className={inputCls} placeholder="X-Api-Key" /></Field>
      )}
      {(kind === "webhook" || auth !== "none") && (
        <Field label={kind === "webhook" ? "Secreto de firma (opcional)" : "Token o clave"} className="sm:col-span-2"
          hint={kind === "webhook" ? "Si lo indica, cada envío lleva X-Hera-Signature (HMAC-SHA256) para que el receptor lo verifique." : "Se guarda cifrado y nunca se vuelve a mostrar."}>
          <PasswordInput name="secret" autoComplete="off" className={inputCls} />
        </Field>
      )}
      {kind === "webhook" && (
        <fieldset className="sm:col-span-2">
          <legend className="text-sm text-pla-dim">Eventos</legend>
          <div className="mt-2 space-y-2">
            {catalog.events.map((ev) => (
              <label key={ev.event} className="flex items-start gap-2 text-sm">
                <input type="checkbox" name="events" value={ev.event} className="mt-0.5 size-4 accent-[var(--color-accent)]"
                  defaultChecked={ev.event === "inventario.stock_bajo"} />
                <span>{ev.label}<span className="ml-2 text-xs text-plum-400">{ev.event}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {error && <div className="sm:col-span-2"><Notice kind="error">{error}</Notice></div>}
      <div className="sm:col-span-2"><Button variant="primary" disabled={busy}>{busy ? "Guardando…" : "Guardar conexión"}</Button></div>
    </form>
  );
}

function CallForm({ c }: { c: Integration }) {
  const tools = c.tools_cache ?? [];
  const [tool, setTool] = useState(tools[0]?.name ?? "");
  const [result, setResult] = useState<{ ok: boolean; status_code: number | null; duration_ms: number; error: string | null; result: unknown } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const selected = tools.find((t) => t.name === tool);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    let json: Record<string, unknown>;
    try {
      const raw = String(f.get("payload") ?? "").trim();
      const parsed = raw ? JSON.parse(raw) : undefined;
      json = c.kind === "mcp_server"
        ? { tool, arguments: parsed ?? {} }
        : { method: f.get("method"), path: f.get("path"), body: parsed ?? null };
    } catch {
      setError("El contenido no es JSON válido");
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api(`/integrations/connections/${c.id}/call`, { json }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "La llamada falló");
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="grid gap-4">
      {c.kind === "mcp_server" ? (
        <>
          <Field label="Herramienta">
            <select value={tool} onChange={(e) => setTool(e.target.value)} className={inputCls}>
              {tools.map((t) => <option key={t.name} value={t.name}>{t.title || t.name}</option>)}
            </select>
          </Field>
          {selected?.description && <p className="text-sm text-pla-dim">{selected.description}</p>}
          <Field label="Argumentos (JSON)" hint={selected?.input_schema ? `Esquema: ${JSON.stringify(selected.input_schema.properties ?? {})}`.slice(0, 300) : undefined}>
            <textarea name="payload" rows={4} className={`${inputCls} font-mono text-xs`} placeholder="{}" />
          </Field>
        </>
      ) : (
        <>
          <div className="grid grid-cols-[7rem_1fr] gap-3">
            <Field label="Método">
              <select name="method" defaultValue="GET" className={inputCls}>
                {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => <option key={m}>{m}</option>)}
              </select>
            </Field>
            <Field label="Ruta" hint={`Relativa a ${c.base_url}`}><input name="path" className={inputCls} placeholder="ordenes" /></Field>
          </div>
          <Field label="Cuerpo (JSON, opcional)"><textarea name="payload" rows={4} className={`${inputCls} font-mono text-xs`} /></Field>
        </>
      )}
      {error && <Notice kind="error">{error}</Notice>}
      <div><Button variant="primary" disabled={busy}>{busy ? "Llamando…" : "Ejecutar llamada"}</Button></div>
      {result && (
        <div>
          <Notice kind={result.ok ? "ok" : "error"}>
            {result.ok ? "Correcta" : result.error ?? "Fallida"}{result.status_code ? ` · HTTP ${result.status_code}` : ""} · {result.duration_ms} ms
          </Notice>
          <pre className="mt-2 max-h-72 overflow-auto rounded-[4px] bg-plum-950 p-3 text-xs">{JSON.stringify(result.result, null, 2)}</pre>
        </div>
      )}
    </form>
  );
}

function History({ c }: { c: Integration }) {
  const [rows, setRows] = useState<Delivery[] | null>(null);
  useEffect(() => { api<Delivery[]>(`/integrations/connections/${c.id}/deliveries`).then(setRows).catch(() => setRows([])); }, [c.id]);
  if (!rows) return <p className="text-pla-dim" aria-busy="true">Cargando…</p>;
  if (rows.length === 0) return <p className="text-pla-dim">Todavía no hay envíos ni llamadas.</p>;
  return (
    <table className="w-full text-sm">
      <thead><tr className="text-left text-pla-dim"><th className="py-1 font-normal">Cuándo</th><th className="font-normal">Acción</th><th className="font-normal">Resultado</th></tr></thead>
      <tbody>
        {rows.map((d) => (
          <tr key={d.id} className="border-t border-plum-800">
            <td className="py-1.5 pr-3 whitespace-nowrap">{when(d.created_at)}</td>
            <td className="pr-3"><code>{d.action}</code></td>
            <td className={d.ok ? "text-ok" : "text-fault"}>{d.ok ? `OK${d.status_code ? ` · ${d.status_code}` : ""}` : d.error ?? "Error"}{d.duration_ms != null && <span className="text-plum-400"> · {d.duration_ms} ms</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
