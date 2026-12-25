"use client";

import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import { BrandLogo } from "@/components/Brand";
import FilamentField from "@/components/FilamentField";
import PasswordInput from "@/components/PasswordInput";
import { Snow, StringLights, useSeason } from "@/components/Season";
import { api } from "@/lib/api";
import { seasonGreeting } from "@/lib/season";

const field = "mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2.5";

const noop = () => () => undefined;

export default function Login() {
  const router = useRouter();
  const season = useSeason();
  const expired = useSyncExternalStore(noop, () => window.location.search.includes("motivo=sesion"), () => false);
  const [mode, setMode] = useState<"login" | "recover" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function login(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api("/auth/login", { json: { email: f.get("email"), password: f.get("password") } });
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo iniciar sesión");
      setBusy(false);
    }
  }

  async function recover(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ detail: string }>("/auth/recovery", { json: { email: f.get("email") } });
      setSent(r.detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo enviar la solicitud");
    }
    setBusy(false);
  }

  async function register(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("password") !== f.get("repeat")) { setError("Las contraseñas no coinciden"); return; }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/register", { json: Object.fromEntries(
        ["full_name", "email", "password", "company", "job_title", "department"].map((k) => [k, f.get(k)])) });
      router.replace("/solicitudes/nueva");
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo crear la cuenta");
      setBusy(false);
    }
  }

  function switchTo(m: "login" | "recover" | "register") {
    setMode(m);
    setError(null);
    setSent(null);
  }

  return (
    <main className="grid min-h-dvh md:grid-cols-[1fr_28rem]">
      <section className="login-stage relative hidden overflow-hidden md:block">
        <FilamentField tree={season === "navidad"} />
        <Snow />
        <div className="pointer-events-none relative flex h-full flex-col justify-between p-12">
          <BrandLogo className="reveal w-[min(20rem,60%)] drop-shadow-[0_0_24px_rgb(255_79_180/0.35)]" />
          <div className="login-copy reveal max-w-md" style={{ animationDelay: "120ms" }}>
            <p className="h-cond text-4xl leading-tight text-pla">El taller de impresión 3D, en tiempo real.</p>
            <ul className="mt-5 space-y-2 text-pla-dim">
              <li>Estado de cada impresora mientras trabaja.</li>
              <li>Filamento controlado al gramo, bobina por bobina.</li>
              <li>Solicitudes, reservas y costos en un solo lugar.</li>
            </ul>
            <p className="mt-6 text-sm text-plum-400">Mueva el cursor: la boquilla lo sigue.</p>
          </div>
        </div>
      </section>

      <section className="relative flex items-center px-6 py-14 sm:px-8">
        <StringLights className="absolute inset-x-0 top-0" />
        <div className="w-full max-w-sm">
          <BrandLogo className="mb-8 w-44 md:hidden" />
          {season && <p className="mb-6 text-[var(--season-warm)]">{seasonGreeting(new Date())}</p>}

          {mode === "login" ? (
            <form key="login" onSubmit={login} className="reveal space-y-5">
              <h1 className="h-cond text-3xl">Acceso</h1>
              {expired && !error && <p role="status" className="text-sm text-pause">Su sesión venció. Entre de nuevo para continuar.</p>}
              <label className="block">
                <span className="text-sm text-pla-dim">Correo o usuario</span>
                <input name="email" type="text" required autoComplete="username" autoCapitalize="none" spellCheck={false} className={field} />
              </label>
              <label className="block">
                <span className="text-sm text-pla-dim">Contraseña</span>
                <PasswordInput name="password" required autoComplete="current-password" className={field} />
              </label>
              {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
              <button type="submit" disabled={busy} className="btn btn-primary w-full rounded-[4px] bg-accent px-4 py-2.5 font-semibold text-plum-950 disabled:opacity-60">
                {busy ? <span className="inline-flex items-center gap-2"><span className="spinner" aria-hidden="true" />Entrando…</span> : "Entrar"}
              </button>
              <p className="border-t border-plum-800 pt-5 text-sm text-pla-dim">
                ¿Necesita imprimir algo y no tiene cuenta?{" "}
                <button type="button" onClick={() => switchTo("register")} className="link-underline text-accent">Crear cuenta</button>
              </p>
              <button type="button" onClick={() => switchTo("recover")} className="link-underline py-1 text-sm text-pla-dim hover:text-accent">
                ¿Olvidó su contraseña?
              </button>
            </form>
          ) : mode === "register" ? (
            <form key="register" onSubmit={register} className="reveal space-y-4">
              <h1 className="h-cond text-3xl">Crear cuenta</h1>
              <p className="text-sm text-pla-dim">Para pedir trabajos al taller y seguir en qué fase van.</p>
              <label className="block"><span className="text-sm text-pla-dim">Nombre y apellido</span>
                <input name="full_name" required minLength={2} maxLength={120} autoComplete="name" className={field} /></label>
              <label className="block"><span className="text-sm text-pla-dim">Correo</span>
                <input name="email" type="email" required autoComplete="email" className={field} /></label>
              <label className="block"><span className="text-sm text-pla-dim">Empresa donde trabaja</span>
                <input name="company" required minLength={2} maxLength={160} autoComplete="organization" className={field} /></label>
              <div className="grid grid-cols-2 gap-3">
                <label className="block"><span className="text-sm text-pla-dim">Puesto</span>
                  <input name="job_title" required minLength={2} maxLength={120} autoComplete="organization-title" className={field} /></label>
                <label className="block"><span className="text-sm text-pla-dim">Departamento</span>
                  <input name="department" required minLength={2} maxLength={120} className={field} /></label>
              </div>
              <label className="block"><span className="text-sm text-pla-dim">Contraseña (mínimo 12 caracteres)</span>
                <PasswordInput name="password" required minLength={12} autoComplete="new-password" className={field} /></label>
              <label className="block"><span className="text-sm text-pla-dim">Repetir contraseña</span>
                <PasswordInput name="repeat" required minLength={12} autoComplete="new-password" className={field} /></label>
              {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
              <button type="submit" disabled={busy} className="btn btn-primary w-full rounded-[4px] bg-accent px-4 py-2.5 font-semibold text-plum-950 disabled:opacity-60">
                {busy ? <span className="flex items-center justify-center gap-2"><span className="spinner" aria-hidden />Creando…</span> : "Crear cuenta"}
              </button>
              <button type="button" onClick={() => switchTo("login")} className="link-underline py-1 text-sm text-pla-dim hover:text-accent">
                ← Ya tengo cuenta
              </button>
            </form>
          ) : (
            <form key="recover" onSubmit={recover} className="reveal space-y-5">
              <h1 className="h-cond text-3xl">Recuperar contraseña</h1>
              <p className="text-sm text-pla-dim">
                Escriba su correo o usuario. La administración de HERA recibirá la solicitud y le dará una contraseña temporal.
              </p>
              {sent ? (
                <p role="status" className="rounded-[4px] border border-ok/40 bg-ok/10 p-3 text-sm text-ok">{sent}</p>
              ) : (
                <>
                  <label className="block">
                    <span className="text-sm text-pla-dim">Correo o usuario</span>
                    <input name="email" type="text" required autoComplete="username" autoCapitalize="none" spellCheck={false} className={field} />
                  </label>
                  {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
                  <button type="submit" disabled={busy} className="btn btn-primary w-full rounded-[4px] bg-accent px-4 py-2.5 font-semibold text-plum-950 disabled:opacity-60">
                    {busy ? "Enviando…" : "Enviar solicitud"}
                  </button>
                </>
              )}
              <button type="button" onClick={() => switchTo("login")} className="link-underline py-1 text-sm text-pla-dim hover:text-accent">
                ← Volver al acceso
              </button>
            </form>
          )}
        </div>
      </section>
    </main>
  );
}
