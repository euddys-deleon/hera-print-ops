"use client";

import PasswordInput from "@/components/PasswordInput";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { BrandLoading, BrandLogo } from "@/components/Brand";
import { ConfirmProvider } from "@/components/Confirm";
import { Icon, type IconName } from "@/components/Icons";
import { SeasonToggle, StringLights } from "@/components/Season";
import { api, ApiError, SESSION_LOST } from "@/lib/api";
import type { Session } from "@/lib/types";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";

const SessionCtx = createContext<Session | null>(null);
export const useSession = () => useContext(SessionCtx);
export const can = (s: Session | null, perm: string) => !!s?.permissions.includes(perm);

type Section = { href: string; label: string; perm: string | string[]; icon: IconName | null; short?: string };
const STAFF = ["requests:work", "requests:manage"];

// Cada sección aparece solo si el rol tiene el permiso que la API exige.
const GROUPS: { title: string; items: Section[] }[] = [
  { title: "Trabajos", items: [
    { href: "/", label: "Panel", perm: "dashboard:view", icon: "panel" },
    { href: "/cola", label: "Cola de producción", short: "Cola", perm: STAFF, icon: "queue" },
    { href: "/solicitudes", label: "Mis solicitudes", short: "Solicitudes", perm: "requests:create", icon: "requests" },
    { href: "/proyectos", label: "Proyectos", perm: "requests:manage", icon: null },
  ] },
  { title: "Taller", items: [
    { href: "/impresoras", label: "Impresoras", short: "Máquinas", perm: "printers:view", icon: "printer" },
    { href: "/inventario", label: "Inventario", perm: "inventory:view", icon: "spool" },
    { href: "/mantenimiento", label: "Mantenimiento", perm: "printers:view", icon: null },
  ] },
  { title: "Gestión", items: [
    { href: "/costos", label: "Costos", perm: "costs:manage", icon: null },
    { href: "/informes", label: "Informes", perm: "reports:view", icon: null },
    { href: "/integraciones", label: "Integraciones", perm: "integrations:manage", icon: null },
    { href: "/usuarios", label: "Usuarios", perm: "users:manage", icon: null },
  ] },
];
const SECTIONS = GROUPS.flatMap((g) => g.items);
const ROLE_LABEL: Record<Session["user"]["role"], string> = {
  admin: "Administración",
  production_manager: "Responsable de producción",
  operator: "Operación",
  requester: "Solicitante",
  viewer: "Solo lectura",
};
const allowed = (s: Session, perm: string | string[]) => (Array.isArray(perm) ? perm : [perm]).some((p) => can(s, p));

/** ¿Puede abrir esta dirección? La ficha de una solicitud la ven quien la pidió y el taller. */
function canOpen(s: Session, path: string): boolean {
  if (/^\/solicitudes\/(?!nueva$)/.test(path)) return allowed(s, ["requests:create", ...STAFF]);
  const sec = SECTIONS.find((x) => (x.href === "/" ? path === "/" : path === x.href || path.startsWith(`${x.href}/`)));
  return !sec || allowed(s, sec.perm);
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [failed, setFailed] = useState(false);
  const [pwOpen, setPwOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const router = useRouter();
  const path = usePathname();

  const enter = useCallback(() => {
    api<Session>("/auth/me")
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/acceso");
        else setFailed(true);
      });
  }, [router]);
  useEffect(() => {
    enter();
    // La sesión puede vencer con la pantalla abierta: se vuelve al acceso en vez de llenar todo de errores.
    const lost = () => router.replace("/acceso?motivo=sesion");
    window.addEventListener(SESSION_LOST, lost);
    return () => window.removeEventListener(SESSION_LOST, lost);
  }, [enter, router]);

  // Quien solo pide trabajos entra directo a sus solicitudes.
  const home = session && !can(session, "dashboard:view") ? "/solicitudes" : "/";
  const redirecting = !!session && path === "/" && home !== "/";
  useEffect(() => {
    if (redirecting) router.replace(home);
  }, [redirecting, home, router]);

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/acceso");
  }

  if (failed)
    return (
      <main className="grid min-h-dvh place-items-center p-8 text-center">
        <div>
          <span className="brand-symbol mx-auto block w-16" aria-hidden />
          <h1 className="h-cond mt-5 text-3xl">HERA no responde</h1>
          <p className="mt-2 max-w-sm text-pla-dim">Puede ser la red o el servidor. Si continúa, avise a soporte@sirynix.com.</p>
          <Button variant="primary" className="mt-5" onClick={() => { setFailed(false); enter(); }}>Reintentar</Button>
        </div>
      </main>
    );
  if (!session || redirecting) return <BrandLoading />;

  const visible = GROUPS.map((g) => ({ ...g, items: g.items.filter((l) => allowed(session, l.perm)) })).filter((g) => g.items.length);
  const isActive = (href: string) => (href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`));
  const quick = visible.flatMap((g) => g.items).filter((l) => l.icon).slice(0, 4);
  const role = session.user.job_title?.trim() || ROLE_LABEL[session.user.role];

  const links = (onGo?: () => void) => visible.map((g) => (
    <div key={g.title} role="group" aria-label={g.title}>
      {visible.length > 1 && <p className="px-3 pb-1 text-xs text-plum-400">{g.title}</p>}
      {g.items.map((l) => (
        <Link key={l.href} href={l.href} onClick={onGo} aria-current={isActive(l.href) ? "page" : undefined}
          className={`nav-link block rounded-[4px] px-3 py-2.5 text-[0.95rem] md:py-1.5 ${
            isActive(l.href) ? "bg-plum-800 text-pla" : "text-pla-dim hover:bg-plum-850 hover:text-pla"}`}>
          {l.label}
        </Link>
      ))}
    </div>
  ));

  return (
    <SessionCtx.Provider value={session}>
      <ConfirmProvider>
        <a href="#contenido" className="skip-link">Ir al contenido</a>
        <div className="min-h-dvh md:grid md:grid-cols-[13.5rem_1fr]">
          <header className="side sticky top-0 z-20 border-b border-plum-700 bg-plum-950 md:hidden">
            <div className="flex items-center justify-between px-5 py-3">
              <Link href={home} aria-label="HERA, ir al inicio"><BrandLogo className="w-28" /></Link>
              <p className="text-xs text-plum-400">Taller de SIRYNIX</p>
            </div>
            <StringLights className="absolute inset-x-0 top-full" />
          </header>

          <aside className="side hidden border-r border-plum-700 bg-plum-950 md:sticky md:top-0 md:flex md:h-dvh md:flex-col">
            <Link href={home} className="block px-5 pt-5 pb-3" aria-label="HERA, ir al inicio">
              <BrandLogo className="w-40" />
              <p className="mt-2 text-xs text-plum-400">Taller de SIRYNIX</p>
            </Link>
            <StringLights className="shrink-0" />
            <nav aria-label="Secciones" className="min-h-0 flex-1 space-y-4 overflow-y-auto px-2 py-3">{links()}</nav>
            <div className="shrink-0 border-t border-plum-800 px-5 pt-4 pb-5">
              <p className="truncate text-[0.95rem] font-semibold leading-tight text-pla">{session.user.full_name}</p>
              <p className="mt-1 truncate text-xs leading-snug text-plum-400">{role}</p>
              <SeasonToggle className="mt-3 w-full py-1 text-[0.8rem]" />
              <div className="mt-2 flex items-center justify-between gap-3 text-[0.8rem]">
                <button onClick={() => setPwOpen(true)} className="link-underline whitespace-nowrap py-1 text-pla-dim hover:text-pla">Mi contraseña</button>
                <button onClick={logout} className="link-underline whitespace-nowrap py-1 text-pla-dim hover:text-accent">Cerrar sesión</button>
              </div>
            </div>
          </aside>

          <main id="contenido" tabIndex={-1} key={path} className="page-enter min-w-0 px-5 pt-7 pb-28 outline-none md:px-10 md:py-9">
            {canOpen(session, path) ? children : (
              <div className="max-w-lg">
                <h1 className="h-cond text-4xl">Esta sección no es para su rol</h1>
                <p className="mt-2 text-pla-dim">Su cuenta entra como {ROLE_LABEL[session.user.role].toLowerCase()}. Si necesita acceso, pídalo a la administración de HERA.</p>
                <Link href={home} className="mt-4 inline-block py-1 text-accent underline underline-offset-4">Volver al inicio</Link>
              </div>
            )}
          </main>

          {/* Móvil: lo más usado al alcance del pulgar; el resto y la cuenta, en Menú. */}
          <nav aria-label="Accesos rápidos" className="fixed inset-x-0 bottom-0 z-20 grid auto-cols-fr grid-flow-col border-t border-plum-700 bg-plum-950 pb-[env(safe-area-inset-bottom)] md:hidden">
            {quick.map((l) => (
              <Link key={l.href} href={l.href} aria-current={isActive(l.href) ? "page" : undefined}
                className={`flex min-h-14 flex-col items-center justify-center gap-0.5 text-[0.7rem] ${isActive(l.href) ? "text-accent" : "text-pla-dim"}`}>
                <Icon name={l.icon!} />{l.short ?? l.label}
              </Link>
            ))}
            <button onClick={() => setMenuOpen(true)} aria-haspopup="dialog" className="flex min-h-14 flex-col items-center justify-center gap-0.5 text-[0.7rem] text-pla-dim">
              <Icon name="menu" />Menú
            </button>
          </nav>
        </div>

        <Modal open={menuOpen} onClose={() => setMenuOpen(false)} title="Menú" size="sm">
          <nav aria-label="Todas las secciones" className="space-y-4">{links(() => setMenuOpen(false))}</nav>
          <div className="mt-5 border-t border-plum-800 px-3 pt-4">
            <p className="font-semibold">{session.user.full_name}</p>
            <p className="text-sm text-plum-400">{role}</p>
            <SeasonToggle className="mt-2 w-full py-3" />
            <button onClick={() => { setMenuOpen(false); setPwOpen(true); }} className="block w-full py-3 text-left text-pla-dim hover:text-pla">Cambiar mi contraseña</button>
            <button onClick={logout} className="block w-full py-3 text-left text-pla-dim hover:text-accent">Cerrar sesión</button>
          </div>
        </Modal>
        <Modal open={pwOpen} onClose={() => setPwOpen(false)} title="Cambiar mi contraseña" size="sm">
          <OwnPassword onDone={() => setPwOpen(false)} />
        </Modal>
      </ConfirmProvider>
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
