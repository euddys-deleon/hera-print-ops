"use client";

import PasswordInput from "@/components/PasswordInput";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Session } from "@/lib/types";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";

const SessionCtx = createContext<Session | null>(null);
export const useSession = () => useContext(SessionCtx);
export const can = (s: Session | null, perm: string) => !!s?.permissions.includes(perm);

// Cada sección aparece solo si el rol tiene el permiso que la API exige.
const LIVE: { href: string; label: string; perm: string | string[] }[] = [
  { href: "/", label: "Panel", perm: "dashboard:view" },
  { href: "/cola", label: "Cola de producción", perm: ["requests:work", "requests:manage"] },
  { href: "/solicitudes", label: "Mis solicitudes", perm: "requests:create" },
  { href: "/impresoras", label: "Impresoras", perm: "printers:view" },
  { href: "/inventario", label: "Inventario", perm: "inventory:view" },
  { href: "/integraciones", label: "Integraciones", perm: "integrations:manage" },
  { href: "/usuarios", label: "Usuarios", perm: "users:manage" },
];
const allowed = (s: Session | null, perm: string | string[]) =>
  (Array.isArray(perm) ? perm : [perm]).some((p) => can(s, p));

// Secciones que aún no existen: se nombran con su fase, sin enlaces que no lleven a nada.
const UPCOMING: [string, number][] = [
  ["Proyectos", 2],
  ["Costos", 2],
  ["Impresora láser", 5],
  ["Mantenimiento", 5],
  ["Informes", 5],
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [failed, setFailed] = useState(false);
  const [pwOpen, setPwOpen] = useState(false);
  const router = useRouter();
  const path = usePathname();

  useEffect(() => {
    api<Session>("/auth/me")
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/acceso");
        else setFailed(true);
      });
  }, [router]);

  // Quien solo pide impresiones entra directo a sus solicitudes.
  const home = session && !can(session, "dashboard:view") ? "/solicitudes" : "/";
  useEffect(() => {
    if (session && path === "/" && home !== "/") router.replace(home);
  }, [session, path, home, router]);

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/acceso");
  }

  if (failed)
    return (
      <main className="grid min-h-dvh place-items-center p-8 text-center">
        <div>
          <p className="h-cond text-2xl">No se pudo contactar con el servidor de HERA</p>
          <p className="mt-2 text-pla-dim">Compruebe que el servicio de la API está en marcha y recargue la página.</p>
        </div>
      </main>
    );
  if (!session) return <div className="min-h-dvh" aria-busy="true" />;

  return (
    <SessionCtx.Provider value={session}>
      <div className="min-h-dvh md:grid md:grid-cols-[13.5rem_1fr]">
        <aside className="border-b border-plum-700 bg-plum-950 md:sticky md:top-0 md:h-dvh md:border-r md:border-b-0">
          <Link href={home} className="flex items-center justify-between px-5 pt-5 pb-4 md:block" aria-label="HERA, ir al inicio">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/marca/hera-logo.png" alt="HERA" width={170} height={64} className="brand-mark w-32 md:w-40" />
            <p className="text-xs text-plum-400 md:mt-2">Impresión 3D de SIRYNIX</p>
          </Link>
          <nav aria-label="Secciones" className="flex gap-1 overflow-x-auto px-3 pb-3 md:block md:space-y-0.5">
            {LIVE.filter((l) => allowed(session, l.perm)).map((l) => {
              const active = l.href === "/" ? path === "/" : path.startsWith(l.href);
              return (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={active ? "page" : undefined}
                  className={`nav-link block shrink-0 rounded-[4px] px-3 py-2 text-[0.95rem] ${
                    active ? "bg-plum-800 text-pla" : "text-pla-dim hover:bg-plum-850 hover:text-pla"
                  }`}
                >
                  {l.label}
                </Link>
              );
            })}
            <button onClick={logout} className="shrink-0 rounded-[4px] px-3 py-2 text-[0.95rem] text-plum-400 hover:text-pla md:hidden">
              Salir
            </button>
          </nav>
          {can(session, "dashboard:view") && <div className="hidden px-6 pt-4 md:block">
            <p className="text-xs text-plum-500">En construcción</p>
            <ul className="mt-2 space-y-1.5 text-sm text-plum-500">
              {UPCOMING.map(([name, phase]) => (
                <li key={name} className="flex justify-between">
                  <span>{name}</span>
                  <span className="text-xs">fase {phase}</span>
                </li>
              ))}
            </ul>
          </div>}
          <div className="hidden border-t border-plum-800 px-6 py-4 md:absolute md:inset-x-0 md:bottom-0 md:block">
            <p className="truncate text-sm">{session.user.full_name}</p>
            <div className="mt-1 flex gap-4">
              <button onClick={() => setPwOpen(true)} className="link-underline whitespace-nowrap text-sm text-plum-400 hover:text-pla">
                Mi contraseña
              </button>
              <button onClick={logout} className="link-underline whitespace-nowrap text-sm text-plum-400 hover:text-pla">
                Cerrar sesión
              </button>
            </div>
          </div>
        </aside>
        <main key={path} className="page-enter min-w-0 px-5 py-6 md:px-10 md:py-9">{children}</main>
      </div>
      <Modal open={pwOpen} onClose={() => setPwOpen(false)} title="Cambiar mi contraseña">
        <OwnPassword onDone={() => setPwOpen(false)} />
      </Modal>
    </SessionCtx.Provider>
  );
}

function OwnPassword({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const next = String(f.get("next") ?? "");
    if (next !== String(f.get("repeat") ?? "")) { setError("Las contraseñas nuevas no coinciden"); return; }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password", { json: { current_password: f.get("current"), new_password: next } });
      setOk(true);
      setTimeout(onDone, 1200);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo cambiar");
    }
    setBusy(false);
  }
  return (
    <form onSubmit={submit} className="grid gap-4">
      <Field label="Contraseña actual"><PasswordInput name="current" required autoComplete="current-password" className={inputCls} /></Field>
      <Field label="Nueva contraseña" hint="Mínimo 12 caracteres. Se cerrarán sus otras sesiones."><PasswordInput name="next" required minLength={12} autoComplete="new-password" className={inputCls} /></Field>
      <Field label="Repetir nueva contraseña"><PasswordInput name="repeat" required minLength={12} autoComplete="new-password" className={inputCls} /></Field>
      {error && <Notice kind="error">{error}</Notice>}
      {ok && <Notice kind="ok">Contraseña cambiada</Notice>}
      <div><Button variant="primary" disabled={busy}>{busy ? "Guardando…" : "Cambiar contraseña"}</Button></div>
    </form>
  );
}
