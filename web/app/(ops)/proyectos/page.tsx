"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { can, useSession } from "@/components/Shell";
import ProjectForm from "@/components/ProjectForm";
import { Button, Empty, Loading, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { day, rd } from "@/lib/format";
import type { Project } from "@/lib/types";

export default function Projects() {
  const session = useSession();
  const [rows, setRows] = useState<Project[] | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => { api<Project[]>("/projects").then(setRows).catch((e) => setError(e.message)); }, []);
  useEffect(load, [load]);

  if (!can(session, "requests:manage")) return <Notice kind="error">Los proyectos los gestiona producción.</Notice>;

  return (
    <div className="max-w-5xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Proyectos</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">Agrupe solicitudes de un mismo encargo para ver su avance y su costo juntos.</p>
        </div>
        <Button variant="primary" onClick={() => setOpen(true)}>Nuevo proyecto</Button>
      </header>
      {!rows ? <Loading text="Cargando proyectos…" error={error} onRetry={load} /> : error && <div className="mt-5"><Notice kind="error">{error}</Notice></div>}
      {rows && rows.length === 0 && (
        <Empty title="Aún no hay proyectos" action={<Button variant="primary" onClick={() => setOpen(true)}>Crear el primero</Button>}>
          Después asígnele solicitudes desde la ficha de cada una en la cola.
        </Empty>
      )}
      <ul className="mt-6 grid gap-4 md:grid-cols-2">
        {(rows ?? []).map((p, i) => (
          <li key={p.id} className="reveal" style={{ animationDelay: `${i * 50}ms` }}>
            <Link href={`/proyectos/${p.id}`} className={`lift block rounded-[6px] border border-plum-700 bg-plum-900 p-5 hover:border-accent ${p.status === "closed" ? "opacity-60" : ""}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-lg font-medium text-pla">{p.name}</p>
                  <p className="text-sm text-pla-dim">{p.client ?? "Sin cliente"}{p.due_date ? ` · entrega ${day(p.due_date)}` : ""}</p>
                </div>
                <span className="h-cond text-3xl tabular-nums">{p.progress_pct ?? 0}%</span>
              </div>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-plum-800" aria-hidden>
                <span className="block h-full bg-gradient-to-r from-accent-deep to-accent" style={{ width: `${p.progress_pct ?? 0}%` }} />
              </div>
              <p className="mt-2 text-xs text-plum-400">
                {p.requests_total} solicitud{p.requests_total === 1 ? "" : "es"} · {p.requests_open} abierta{p.requests_open === 1 ? "" : "s"}
                {p.est_total ? ` · costo est. ${rd(p.est_total)}${p.est_incomplete ? " (parcial)" : ""}` : ""}
                {p.status === "closed" ? " · cerrado" : ""}
              </p>
            </Link>
          </li>
        ))}
      </ul>
      <Modal open={open} onClose={() => setOpen(false)} title="Nuevo proyecto">
        <ProjectForm onDone={() => { setOpen(false); load(); }} />
      </Modal>
    </div>
  );
}
