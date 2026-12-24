"use client";

import PasswordInput from "@/components/PasswordInput";
import { useCallback, useEffect, useState } from "react";
import { useConfirm } from "@/components/Confirm";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import type { ManagedUser, RecoveryRequest, Role } from "@/lib/types";

const ROLES: { value: Role; label: string; does: string }[] = [
  { value: "admin", label: "Administración", does: "Todo, incluidos usuarios" },
  { value: "production_manager", label: "Responsable de producción", does: "Todo salvo usuarios; gestiona integraciones" },
  { value: "operator", label: "Operación", does: "Prueba conexiones, mueve inventario y avanza la cola de producción" },
  { value: "requester", label: "Solicitante", does: "Pide impresiones y sigue solo las suyas; no ve el taller" },
  { value: "viewer", label: "Solo lectura", does: "Ve impresoras, inventario y panel" },
];
const roleLabel = (r: Role) => ROLES.find((x) => x.value === r)?.label ?? r;

type Dialog = { mode: "new" } | { mode: "edit"; user: ManagedUser } | { mode: "password"; user: ManagedUser } | null;

export default function Users() {
  const confirm = useConfirm();
  const session = useSession();
  const [users, setUsers] = useState<ManagedUser[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [filter, setFilter] = useState<"active" | "all">("active");
  const [flash, setFlash] = useState<string | null>(null);
  const [recovery, setRecovery] = useState<RecoveryRequest[]>([]);

  const load = useCallback(() => {
    api<ManagedUser[]>("/users").then(setUsers).catch((e) => setError(e.message));
    api<RecoveryRequest[]>("/users/recovery-requests").then(setRecovery).catch(() => setRecovery([]));
  }, []);
  useEffect(load, [load]);

  if (!can(session, "users:manage")) return <Notice kind="error">Solo administración gestiona usuarios.</Notice>;
  const shown = (users ?? []).filter((u) => filter === "all" || u.is_active);
  const done = (msg: string) => { setDialog(null); setError(null); setFlash(msg); load(); };

  async function toggle(u: ManagedUser) {
    if (u.is_active && !(await confirm({ title: `¿Desactivar a ${u.full_name}?`, body: "Se cierran sus sesiones y no podrá entrar. Su historial se conserva y puede reactivar la cuenta.", action: "Desactivar" }))) return;
    try {
      await api(`/users/${u.id}`, { method: "PATCH", json: { is_active: !u.is_active } });
      setError(null);
      setFlash(`${u.is_active ? "Desactivado" : "Reactivado"}: ${u.full_name}`);
    } catch (e) {
      setFlash(null);
      setError(e instanceof Error ? e.message : "No se pudo cambiar el estado");
    }
    load();
  }

  async function closeSessions(u: ManagedUser) {
    try {
      const r = await api<{ closed: number }>(`/users/${u.id}/revoke-sessions`, { method: "POST" });
      setFlash(`Sesiones cerradas de ${u.full_name}: ${r.closed}`);
    } catch (e) { setFlash(null); setError(e instanceof Error ? e.message : "No se pudieron cerrar las sesiones"); }
    load();
  }

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Usuarios</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">
            Quién entra a HERA y qué puede hacer. Un cambio de rol o una desactivación cierra sus sesiones al instante; todo queda en la auditoría.
          </p>
        </div>
        <Button variant="primary" onClick={() => setDialog({ mode: "new" })}>Añadir usuario</Button>
      </header>

      {error && <div className="mt-5"><Notice kind="error">{error}</Notice></div>}
      {flash && <div className="mt-5"><Notice kind="ok">{flash}</Notice></div>}

      {recovery.length > 0 && (
        <section className="reveal mt-6 rounded-[6px] border border-accent/60 bg-plum-900 p-5" aria-labelledby="rec-h">
          <h2 id="rec-h" className="font-semibold text-pla">Piden recuperar su contraseña</h2>
          <p className="mt-1 text-sm text-pla-dim">HERA no envía correos: confirme que es la persona y póngale una contraseña nueva. La solicitud desaparece al hacerlo.</p>
          <ul className="mt-3 divide-y divide-plum-800">
            {recovery.map((r) => {
              const u = users?.find((x) => x.id === r.user_id);
              return (
                <li key={r.user_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <div>
                    <p className="font-medium text-pla">{r.full_name}</p>
                    <p className="text-xs text-pla-dim">{r.email} · lo pidió {when(r.requested_at)}</p>
                  </div>
                  {u && <Button onClick={() => setDialog({ mode: "password", user: u })}>Poner contraseña nueva</Button>}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <div className="mt-6 flex gap-2 text-sm" role="group" aria-label="Filtro">
        {(["active", "all"] as const).map((f) => (
          <button key={f} onClick={() => setFilter(f)} aria-pressed={filter === f}
            className={`rounded-[4px] border px-3 py-1.5 ${filter === f ? "border-accent text-pla" : "border-plum-700 text-pla-dim hover:text-pla"}`}>
            {f === "active" ? "Activos" : "Todos"}
          </button>
        ))}
      </div>

      {!users ? (
        <p className="mt-6 text-pla-dim" aria-busy="true">Cargando usuarios…</p>
      ) : (
        <div className="mt-4 relative overflow-x-auto rounded-[6px] border border-plum-700">
          <table className="w-full text-sm max-md:block md:min-w-[46rem]">
            <thead className="max-md:sr-only bg-plum-900 text-left text-pla-dim">
              <tr>
                <th className="px-4 py-3 font-normal">Persona</th>
                <th className="px-4 py-3 font-normal">Rol</th>
                <th className="px-4 py-3 font-normal">Último acceso</th>
                <th className="px-4 py-3 font-normal">Sesiones</th>
                <th className="px-4 py-3 font-normal"><span className="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody className="max-md:block">
              {shown.map((u) => {
                const me = u.id === session?.user.id;
                return (
                  <tr key={u.id} className={`max-md:block max-md:px-4 max-md:py-4 border-t border-plum-800 ${u.is_active ? "" : "text-plum-400"}`}>
                    <td className="px-4 py-3 max-md:block max-md:p-0">
                      <p className="font-medium text-pla">{u.full_name}{me && <span className="ml-2 text-xs text-accent-soft">usted</span>}</p>
                      <p className="text-xs text-pla-dim">{u.email}{u.department && ` · ${u.department}`}</p>
                      {(u.company || u.job_title) && <p className="text-xs text-plum-400">{[u.job_title, u.company].filter(Boolean).join(", ")}</p>}
                      {!u.is_active && <p className="text-xs text-fault">Desactivado</p>}
                    </td>
                    <td className="px-4 py-3 max-md:mt-2 max-md:block max-md:p-0">{roleLabel(u.role)}</td>
                    <td className="px-4 py-3 max-md:block max-md:p-0 max-md:text-pla-dim"><span className="md:hidden">Último acceso: </span>{u.last_login_at ? when(u.last_login_at) : "nunca"}</td>
                    <td className="px-4 py-3 max-md:block max-md:p-0 max-md:text-pla-dim"><span className="md:hidden">Sesiones abiertas: </span>{u.active_sessions ?? 0}</td>
                    <td className="px-4 py-3 max-md:mt-3 max-md:block max-md:p-0">
                      <div className="flex flex-wrap gap-2 md:justify-end">
                        <Button onClick={() => setDialog({ mode: "edit", user: u })}>Editar</Button>
                        <Button onClick={() => setDialog({ mode: "password", user: u })}>Contraseña</Button>
                        {!!u.active_sessions && !me && <Button onClick={() => closeSessions(u)}>Cerrar sesiones</Button>}
                        {!me && <Button variant={u.is_active ? "danger" : "quiet"} onClick={() => toggle(u)}>{u.is_active ? "Desactivar" : "Reactivar"}</Button>}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {shown.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-6 text-pla-dim">No hay usuarios con este filtro.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      <details className="mt-8 max-w-3xl text-sm">
        <summary className="cursor-pointer text-pla-dim hover:text-pla">Qué puede hacer cada rol</summary>
        <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-[14rem_1fr]">
          {ROLES.map((r) => (<div key={r.value} className="contents"><dt className="font-medium">{r.label}</dt><dd className="text-pla-dim">{r.does}</dd></div>))}
        </dl>
      </details>

      <Modal open={dialog !== null} onClose={() => setDialog(null)}
        title={dialog?.mode === "new" ? "Añadir usuario" : dialog?.mode === "edit" ? `Editar a ${dialog.user.full_name}` : dialog ? `Nueva contraseña para ${dialog.user.full_name}` : ""}>
        {dialog?.mode === "new" && <UserForm onDone={() => done("Usuario creado")} />}
        {dialog?.mode === "edit" && <UserForm user={dialog.user} self={dialog.user.id === session?.user.id} onDone={() => done("Cambios guardados")} />}
        {dialog?.mode === "password" && <PasswordForm user={dialog.user} onDone={() => done(`Contraseña restablecida para ${dialog.user.full_name}; sus sesiones se cerraron`)} />}
      </Modal>
    </div>
  );
}

function UserForm({ user, self = false, onDone }: { user?: ManagedUser; self?: boolean; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const str = (k: string) => { const v = String(f.get(k) ?? "").trim(); return v === "" ? null : v; };
    setBusy(true);
    setError(null);
    try {
      if (user) {
        const body: Record<string, unknown> = { full_name: str("full_name"), department: str("department"), company: str("company"), job_title: str("job_title") };
        if (!self) body.role = f.get("role");
        await api(`/users/${user.id}`, { method: "PATCH", json: body });
      } else {
        await api("/users", { json: { email: str("email"), full_name: str("full_name"), department: str("department"),
          company: str("company"), job_title: str("job_title"), role: f.get("role"), password: String(f.get("password") ?? "") } });
      }
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo guardar");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <Field label="Nombre completo"><input name="full_name" required minLength={2} defaultValue={user?.full_name} className={inputCls} /></Field>
      {user ? (
        <Field label="Correo" hint="El correo no se cambia: identifica a la persona en la auditoría."><input value={user.email} disabled className={`${inputCls} opacity-60`} /></Field>
      ) : (
        <Field label="Correo"><input name="email" type="email" required className={inputCls} autoComplete="off" /></Field>
      )}
      <Field label="Rol" hint={self ? "No puede cambiar su propio rol." : undefined}>
        <select name="role" defaultValue={user?.role ?? "operator"} disabled={self} className={inputCls}>
          {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </select>
      </Field>
      <Field label="Departamento (opcional)"><input name="department" defaultValue={user?.department ?? ""} className={inputCls} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Empresa (opcional)"><input name="company" maxLength={160} defaultValue={user?.company ?? ""} className={inputCls} /></Field>
        <Field label="Puesto (opcional)"><input name="job_title" maxLength={120} defaultValue={user?.job_title ?? ""} className={inputCls} /></Field>
      </div>
      {!user && (
        <Field label="Contraseña inicial" className="sm:col-span-2" hint="Mínimo 12 caracteres. Entréguela por un canal privado y pida que la cambie al entrar.">
          <PasswordInput name="password" required minLength={12} autoComplete="new-password" className={inputCls} />
        </Field>
      )}
      {error && <div className="sm:col-span-2"><Notice kind="error">{error}</Notice></div>}
      <div className="sm:col-span-2"><Button variant="primary" disabled={busy}>{busy ? "Guardando…" : user ? "Guardar cambios" : "Añadir usuario"}</Button></div>
    </form>
  );
}

function PasswordForm({ user, onDone }: { user: ManagedUser; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const a = String(f.get("a") ?? ""), b = String(f.get("b") ?? "");
    if (a !== b) { setError("Las contraseñas no coinciden"); return; }
    setBusy(true);
    setError(null);
    try {
      await api(`/users/${user.id}/reset-password`, { json: { new_password: a } });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo restablecer");
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="grid gap-4">
      <p className="text-sm text-pla-dim">Se cerrarán todas las sesiones de {user.email}.</p>
      <Field label="Nueva contraseña" hint="Mínimo 12 caracteres."><PasswordInput name="a" required minLength={12} autoComplete="new-password" className={inputCls} /></Field>
      <Field label="Repetir contraseña"><PasswordInput name="b" required minLength={12} autoComplete="new-password" className={inputCls} /></Field>
      {error && <Notice kind="error">{error}</Notice>}
      <div><Button variant="primary" disabled={busy}>{busy ? "Guardando…" : "Restablecer contraseña"}</Button></div>
    </form>
  );
}
