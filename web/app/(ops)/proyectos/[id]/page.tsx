"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import ProjectForm from "@/components/ProjectForm";
import { LayerGauge, processText, StatusBadge } from "@/components/RequestBits";
import { Button, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { rd } from "@/lib/format";
import type { PrintRequest, Project } from "@/lib/types";

export default function ProjectDetail() {
  const { id } = useParams<{ id: string }>();
  const [p, setP] = useState<Project | null>(null);
  const [rows, setRows] = useState<PrintRequest[]>([]);
  const [edit, setEdit] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Project>(`/projects/${id}`).then(setP).catch((e) => setError(e.message));
    api<PrintRequest[]>(`/requests/queue?include_closed=true&project_id=${id}`).then(setRows).catch(() => setRows([]));
  }, [id]);
  useEffect(load, [load]);

  if (error) return <Notice kind="error">{error}</Notice>;
  if (!p) return <p className="text-pla-dim" aria-busy="true">Cargando el proyecto…</p>;

  return (
    <div className="max-w-5xl">
      <Link href="/proyectos" className="link-underline text-sm text-pla-dim hover:text-accent">← Proyectos</Link>
      <header className="mt-3 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">{p.name}</h1>
          <p className="mt-1 text-pla-dim">{p.client ?? "Sin cliente"}{p.status === "closed" ? " · cerrado" : ""}</p>
        </div>
        <Button onClick={() => setEdit(true)}>Editar</Button>
      </header>
      {p.description && <p className="mt-4 max-w-3xl whitespace-pre-wrap text-pla-dim">{p.description}</p>}

      <dl className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
        {[
          ["Avance", `${p.progress_pct ?? 0}%`],
          ["Solicitudes", `${p.requests_total}`],
          ["Abiertas", `${p.requests_open}`],
          ["Costo estimado", p.est_total ? `${rd(p.est_total)}${p.est_incomplete ? " *" : ""}` : "Sin datos"],
        ].map(([k, v]) => (
          <div key={k} className="rounded-[6px] border border-plum-700 p-4">
            <dt className="text-sm text-plum-400">{k}</dt>
            <dd className="h-cond mt-1 text-3xl tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      {p.est_incomplete && <p className="mt-2 text-xs text-plum-400">* Algunas solicitudes aún no tienen datos de costo completos.</p>}

      <h2 className="h-cond mt-8 text-2xl">Solicitudes</h2>
      {rows.length === 0 ? (
        <p className="mt-2 text-pla-dim">Sin solicitudes. Asígnelas desde la ficha de cada una en la cola de producción.</p>
      ) : (
        <ul className="mt-3 divide-y divide-plum-800 overflow-hidden rounded-[6px] border border-plum-700">
          {rows.map((r) => (
            <li key={r.id}>
              <Link href={`/solicitudes/${r.id}`} className="grid grid-cols-[auto_1fr_auto] items-center gap-4 bg-plum-900 px-4 py-3 hover:bg-plum-850">
                <LayerGauge pct={r.overall_pct} size="sm" />
                <div className="min-w-0">
                  <p className="truncate"><span className="text-plum-400">{r.code}</span> {r.title}</p>
                  <p className="text-xs text-plum-400">{processText(r)} · {r.quantity} u. · {r.requester_name}</p>
                </div>
                <StatusBadge status={r.status} />
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Modal open={edit} onClose={() => setEdit(false)} title="Editar proyecto">
        <ProjectForm project={p} onDone={() => { setEdit(false); load(); }} />
      </Modal>
    </div>
  );
}
