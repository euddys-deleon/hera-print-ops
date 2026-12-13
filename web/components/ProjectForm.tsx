"use client";

import { useState } from "react";
import { Button, Field, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

export default function ProjectForm({ project, onDone }: { project?: Project; onDone: (p: Project) => void }) {
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const v = (k: string) => String(f.get(k) ?? "").trim() || null;
    const body = { name: v("name"), client: v("client"), description: v("description"), due_date: v("due_date"),
      status: v("status") ?? "active" };
    try {
      onDone(await api<Project>(project ? `/projects/${project.id}` : "/projects", { method: project ? "PUT" : "POST", json: body }));
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo guardar"); }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Nombre"><input name="name" required minLength={2} maxLength={160} defaultValue={project?.name} className={inputCls} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Cliente o empresa (opcional)"><input name="client" maxLength={160} defaultValue={project?.client ?? ""} className={inputCls} /></Field>
        <Field label="Fecha de entrega (opcional)"><input name="due_date" type="date" defaultValue={project?.due_date ?? ""} className={inputCls} /></Field>
      </div>
      <Field label="Descripción (opcional)"><textarea name="description" rows={3} maxLength={4000} defaultValue={project?.description ?? ""} className={inputCls} /></Field>
      {project && (
        <Field label="Estado">
          <select name="status" defaultValue={project.status} className={inputCls}>
            <option value="active">Activo</option><option value="closed">Cerrado</option>
          </select>
        </Field>
      )}
      {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
      <div className="flex justify-end"><Button type="submit" variant="primary">{project ? "Guardar" : "Crear proyecto"}</Button></div>
    </form>
  );
}
