"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Session } from "@/lib/types";

const SessionCtx = createContext<Session | null>(null);
export const useSession = () => useContext(SessionCtx);
export const can = (s: Session | null, perm: string) => !!s?.permissions.includes(perm);

const LIVE = [
  { href: "/", label: "Panel" },
  { href: "/impresoras", label: "Impresoras" },
  { href: "/inventario", label: "Inventario" },
];

// Secciones que aún no existen: se nombran con su fase, sin enlaces que no lleven a nada.
const UPCOMING: [string, number][] = [
  ["Cola de producción", 2],
  ["Solicitudes", 2],
  ["Proyectos", 2],
  ["Costos", 2],
  ["Impresora láser", 5],
  ["Mantenimiento", 5],
  ["Informes", 5],
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [failed, setFailed] = useState(false);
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
          <div className="flex items-baseline justify-between px-5 pt-5 pb-4 md:block">
            <p className="h-cond text-3xl tracking-tight text-pla">HERA</p>
            <p className="text-xs text-plum-400 md:mt-1">Impresión 3D · SIRYNIX</p>
          </div>
          <nav aria-label="Secciones" className="flex gap-1 overflow-x-auto px-3 pb-3 md:block md:space-y-0.5">
            {[...LIVE, ...(can(session, "integrations:manage") ? [{ href: "/integraciones", label: "Integraciones" }] : [])].map((l) => {
              const active = l.href === "/" ? path === "/" : path.startsWith(l.href);
              return (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={active ? "page" : undefined}
                  className={`block shrink-0 rounded-[4px] px-3 py-2 text-[0.95rem] ${
                    active ? "bg-plum-800 text-pla shadow-[inset_3px_0_0_var(--color-accent)]" : "text-pla-dim hover:bg-plum-850 hover:text-pla"
                  }`}
                >
                  {l.label}
                </Link>
              );
            })}
          </nav>
          <div className="hidden px-6 pt-4 md:block">
            <p className="text-xs text-plum-500">En construcción</p>
            <ul className="mt-2 space-y-1.5 text-sm text-plum-500">
              {UPCOMING.map(([name, phase]) => (
                <li key={name} className="flex justify-between">
                  <span>{name}</span>
                  <span className="text-xs">fase {phase}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="hidden border-t border-plum-800 px-6 py-4 md:absolute md:inset-x-0 md:bottom-0 md:block">
            <p className="truncate text-sm">{session.user.full_name}</p>
            <button onClick={logout} className="mt-1 text-sm text-plum-400 underline-offset-4 hover:text-pla hover:underline">
              Cerrar sesión
            </button>
          </div>
        </aside>
        <main className="min-w-0 px-5 py-6 md:px-10 md:py-9">{children}</main>
      </div>
    </SessionCtx.Provider>
  );
}
