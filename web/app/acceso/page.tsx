"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import FilamentField from "@/components/FilamentField";
import PasswordInput from "@/components/PasswordInput";
import { api } from "@/lib/api";

const field = "mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2.5";

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "recover">("login");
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

  function switchTo(m: "login" | "recover") {
    setMode(m);
    setError(null);
    setSent(null);
  }

  return (
    <main className="grid min-h-dvh md:grid-cols-[1fr_28rem]">
      <section className="login-stage relative hidden overflow-hidden md:block">
        <FilamentField />
        <div className="pointer-events-none relative flex h-full flex-col justify-between p-12">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/marca/hera-logo.png" alt="HERA" width={320} height={120} className="reveal w-[min(20rem,60%)] drop-shadow-[0_0_24px_rgb(255_79_180/0.35)]" />
          <div className="reveal max-w-md" style={{ animationDelay: "120ms" }}>
            <p className="h-cond text-4xl leading-tight text-pla">El taller de impresión 3D, en tiempo real.</p>
            <ul className="mt-5 space-y-2 text-pla-dim">
              <li>Estado de cada impresora mientras trabaja.</li>
              <li>Filamento controlado al gramo, bobina por bobina.</li>
              <li>Solicitudes, reservas y costos en un solo lugar.</li>
            </ul>
            <p className="mt-6 text-sm text-plum-400">Mueve el cursor: la boquilla te sigue.</p>
          </div>
        </div>
      </section>

      <section className="flex items-center px-8 py-12">
        <div className="w-full max-w-sm">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/marca/hera-logo.png" alt="HERA" width={200} height={75} className="mb-8 w-44 md:hidden" />

          {mode === "login" ? (
            <form key="login" onSubmit={login} className="reveal space-y-5">
              <h1 className="h-cond text-3xl">Acceso</h1>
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
              <button type="button" onClick={() => switchTo("recover")} className="link-underline text-sm text-pla-dim hover:text-accent">
                ¿Olvidaste tu contraseña?
              </button>
            </form>
          ) : (
            <form key="recover" onSubmit={recover} className="reveal space-y-5">
              <h1 className="h-cond text-3xl">Recuperar contraseña</h1>
              <p className="text-sm text-pla-dim">
                Escribe tu correo o usuario. La administración de HERA recibirá la solicitud y te dará una contraseña temporal.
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
              <button type="button" onClick={() => switchTo("login")} className="link-underline text-sm text-pla-dim hover:text-accent">
                ← Volver al acceso
              </button>
            </form>
          )}
        </div>
      </section>
    </main>
  );
}
