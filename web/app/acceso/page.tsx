"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";

export default function Login() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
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

  return (
    <main className="grid min-h-dvh md:grid-cols-[1fr_28rem]">
      <section className="brand-gradient relative hidden overflow-hidden md:block" aria-hidden="true">
        {/* Una pieza a medio imprimir: capas reales de filamento como imagen de la marca. */}
        <div className="absolute inset-x-[18%] bottom-[22%] h-[38%] bg-[repeating-linear-gradient(to_top,rgb(18_7_28/0.55)_0_2px,rgb(18_7_28/0.25)_2px_4px)]" />
        <div className="absolute inset-x-[12%] bottom-[20%] h-[2%] bg-plum-950/70" />
        <p className="h-cond absolute top-10 left-10 text-6xl text-plum-950">HERA</p>
        <p className="absolute top-28 left-10 max-w-xs font-medium text-plum-950">
          Producción, materiales e impresoras del departamento de impresión 3D en un solo lugar.
        </p>
      </section>
      <section className="flex items-center px-8">
        <form onSubmit={submit} className="w-full max-w-sm space-y-5">
          <h1 className="h-cond text-3xl">Acceso</h1>
          <label className="block">
            <span className="text-sm text-pla-dim">Correo o usuario</span>
            <input name="email" type="text" required autoComplete="username" autoCapitalize="none" spellCheck={false}
              className="mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2.5" />
          </label>
          <label className="block">
            <span className="text-sm text-pla-dim">Contraseña</span>
            <input name="password" type="password" required autoComplete="current-password"
              className="mt-1 w-full rounded-[4px] border border-plum-700 bg-plum-850 px-3 py-2.5" />
          </label>
          {error && <p role="alert" className="text-sm text-fault">{error}</p>}
          <button disabled={busy}
            className="w-full rounded-[4px] bg-accent px-4 py-2.5 font-semibold text-plum-950 hover:bg-accent-soft disabled:opacity-60">
            {busy ? "Entrando…" : "Entrar"}
          </button>
        </form>
      </section>
    </main>
  );
}
