"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { aheadText, LayerGauge, StatusBadge } from "@/components/RequestBits";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import type { PrintRequest } from "@/lib/types";

const OPEN = new Set(["received", "reviewing", "approved", "queued", "printing", "post_processing", "ready"]);

export default function MyRequests() {
  const [rows, setRows] = useState<PrintRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () => api<PrintRequest[]>("/requests").then(setRows).catch((e) => setError(e.message));
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, []);

  const open = (rows ?? []).filter((r) => OPEN.has(r.status));
  const closed = (rows ?? []).filter((r) => !OPEN.has(r.status));

  return (
    <div className="max-w-5xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Mis solicitudes</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">Lo que ha pedido al taller, en qué fase va y cuántas solicitudes tiene por delante.</p>
        </div>
        <Link href="/solicitudes/nueva" className="btn btn-primary rounded-[4px] bg-accent px-4 py-2 font-semibold text-plum-950">
          Pedir una impresión
        </Link>
      </header>

      {error && <div className="mt-6"><Notice kind="error">{error}</Notice></div>}
      {!rows && !error && <p className="mt-8 text-pla-dim" aria-busy="true">Cargando sus solicitudes…</p>}

      {rows && rows.length === 0 && (
        <div className="reveal mt-10 rounded-[6px] border border-dashed border-plum-700 p-8 text-center">
          <p className="h-cond text-2xl">Todavía no ha pedido nada</p>
          <p className="mx-auto mt-2 max-w-md text-pla-dim">
            Describa la pieza, adjunte una foto o el modelo 3D y le diremos en qué fase va hasta que esté lista para recoger.
          </p>
          <Link href="/solicitudes/nueva" className="link-underline mt-4 inline-block text-accent">Pedir la primera impresión</Link>
        </div>
      )}

      {open.length > 0 && (
        <ul className="mt-8 grid gap-4">
          {open.map((r, i) => <Row key={r.id} r={r} i={i} />)}
        </ul>
      )}

      {closed.length > 0 && (
        <section className="mt-10">
          <h2 className="text-sm text-plum-400">Cerradas</h2>
          <ul className="mt-3 divide-y divide-plum-800 rounded-[6px] border border-plum-800">
            {closed.map((r) => (
              <li key={r.id}>
                <Link href={`/solicitudes/${r.id}`} className="flex items-center justify-between gap-4 px-4 py-3 hover:bg-plum-850">
                  <span className="min-w-0 truncate"><span className="text-plum-400">{r.code}</span> {r.title}</span>
                  <StatusBadge status={r.status} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Row({ r, i }: { r: PrintRequest; i: number }) {
  const ahead = aheadText(r.ahead);
  return (
    <li className="reveal" style={{ animationDelay: `${i * 60}ms` }}>
      <Link href={`/solicitudes/${r.id}`}
        className="lift group grid grid-cols-[auto_1fr] items-center gap-x-5 gap-y-3 rounded-[6px] border border-plum-700 bg-plum-900 p-4 hover:border-accent sm:grid-cols-[auto_1fr_auto] sm:p-5">
        <LayerGauge pct={r.overall_pct} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="text-xs text-plum-400">{r.code} · enviada {when(r.created_at)}</p>
          <p className="mt-0.5 truncate text-lg font-medium text-pla">{r.title}</p>
          <p className="mt-1 text-sm text-pla-dim">{ahead ?? (r.status_note || "En producción")}</p>
        </div>
        <div className="col-span-2 flex items-center justify-between gap-3 border-t border-plum-800 pt-3 sm:col-span-1 sm:block sm:border-0 sm:pt-0 sm:text-right">
          <p className="h-cond text-3xl tabular-nums">{r.overall_pct ?? 0}%</p>
          <StatusBadge status={r.status} />
        </div>
      </Link>
    </li>
  );
}
