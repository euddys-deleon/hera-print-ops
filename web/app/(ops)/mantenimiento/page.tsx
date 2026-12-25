"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useSession } from "@/components/Shell";
import { Button, Field, inputCls, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { rd, when } from "@/lib/format";
import type { MaintenanceLog, MaintenanceTask, Printer } from "@/lib/types";

const STATE = {
  overdue: { label: "Vencida", tone: "border-fault/60 text-fault", bar: "bg-fault" },
  soon: { label: "Pronto", tone: "border-pause/60 text-pause", bar: "bg-pause" },
  ok: { label: "Al día", tone: "border-ok/50 text-ok", bar: "bg-ok" },
} as const;

type Dlg = { mode: "task" } | { mode: "log"; task?: MaintenanceTask } | null;

export default function Maintenance() {
  const session = useSession();
  const [tasks, setTasks] = useState<MaintenanceTask[] | null>(null);
  const [logs, setLogs] = useState<MaintenanceLog[]>([]);
  const [printers, setPrinters] = useState<Printer[]>([]);
  const [dlg, setDlg] = useState<Dlg>(null);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);

  const load = useCallback(() => {
    api<MaintenanceTask[]>("/maintenance/tasks").then(setTasks).catch((e) => setError(e.message));
    api<MaintenanceLog[]>("/maintenance/logs?limit=50").then(setLogs).catch(() => setLogs([]));
  }, []);
  useEffect(() => {
    load();
    api<Printer[]>("/printers").then(setPrinters).catch(() => setPrinters([]));
  }, [load]);

  const canLog = can(session, "maintenance:log");
  const canManage = can(session, "maintenance:manage");
  const done = (msg: string) => { setDlg(null); setFlash(msg); load(); };
  const overdue = (tasks ?? []).filter((t) => t.state === "overdue").length;

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="h-cond text-4xl">Mantenimiento</h1>
          <p className="mt-1 max-w-2xl text-pla-dim">
            Tareas periódicas de cada máquina y el registro de lo que se hizo. El plazo cuenta en días desde la última vez.
          </p>
        </div>
        <div className="flex gap-2">
          {canManage && <Button onClick={() => setDlg({ mode: "task" })}>Nueva tarea periódica</Button>}
          {canLog && <Button variant="primary" onClick={() => setDlg({ mode: "log" })}>Registrar mantenimiento</Button>}
        </div>
      </header>

      {flash && <div className="mt-5"><Notice kind="ok">{flash}</Notice></div>}
      {error && <div className="mt-5"><Notice kind="error">{error}</Notice></div>}

      <section className="mt-8">
        <div className="flex items-baseline gap-3">
          <h2 className="h-cond text-2xl">Tareas</h2>
          {overdue > 0 && <span className="text-sm text-fault">{overdue} vencida{overdue === 1 ? "" : "s"}</span>}
        </div>
        {!tasks ? <p className="mt-3 text-pla-dim" aria-busy="true">Cargando…</p> : tasks.length === 0 ? (
          <p className="mt-3 rounded-[6px] border border-dashed border-plum-700 p-6 text-pla-dim">
            No hay tareas periódicas. {canManage ? "Cree una, por ejemplo «Limpiar boquilla» cada 30 días." : ""}
          </p>
        ) : (
          <ul className="mt-3 grid gap-3 md:grid-cols-2">
            {tasks.map((t, i) => {
              const s = STATE[t.state];
              const used = Math.min(100, Math.max(0, Math.round(((t.interval_days - t.days_left) / t.interval_days) * 100)));
              return (
                <li key={t.id} className="reveal rounded-[6px] border border-plum-700 bg-plum-900 p-4" style={{ animationDelay: `${i * 40}ms` }}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-pla">{t.name}</p>
                      <p className="text-sm text-pla-dim">{t.printer_name} · cada {t.interval_days} días</p>
                    </div>
                    <span className={`rounded-[3px] border px-2 py-0.5 text-xs ${s.tone}`}>{s.label}</span>
                  </div>
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-plum-800" aria-hidden>
                    <span className={`block h-full ${s.bar}`} style={{ width: `${used}%` }} />
                  </div>
                  <p className="mt-2 text-xs text-plum-400">
                    {t.days_left < 0 ? `Vencida hace ${-t.days_left} día${t.days_left === -1 ? "" : "s"}` : `Toca en ${t.days_left} día${t.days_left === 1 ? "" : "s"}`}
                    {" · "}última vez: {t.last_done_at ? when(t.last_done_at) : "nunca registrada"}
                  </p>
                  {t.instructions && <p className="mt-2 text-sm text-pla-dim">{t.instructions}</p>}
                  {canLog && <Button className="mt-3" onClick={() => setDlg({ mode: "log", task: t })}>Marcar como hecha</Button>}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="mt-10">
        <h2 className="h-cond text-2xl">Historial</h2>
        {logs.length === 0 ? <p className="mt-3 text-pla-dim">Todavía no hay mantenimientos registrados.</p> : (
          <div className="mt-3 relative overflow-x-auto rounded-[6px] border border-plum-700">
            <table className="w-full min-w-[44rem] text-sm">
              <thead className="bg-plum-900 text-left text-pla-dim">
                <tr><th className="px-4 py-2.5 font-normal">Fecha</th><th className="px-4 py-2.5 font-normal">Máquina</th>
                  <th className="px-4 py-2.5 font-normal">Qué se hizo</th><th className="px-4 py-2.5 font-normal">Tipo</th>
                  <th className="px-4 py-2.5 text-right font-normal">Costo</th><th className="px-4 py-2.5 text-right font-normal">Parada</th>
                  <th className="px-4 py-2.5 font-normal">Quién</th></tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id} className="border-t border-plum-800">
                    <td className="whitespace-nowrap px-4 py-2.5">{when(l.done_at)}</td>
                    <td className="px-4 py-2.5">{l.printer_name}</td>
                    <td className="px-4 py-2.5">{l.summary}{l.task_name && <span className="block text-xs text-plum-400">{l.task_name}</span>}</td>
                    <td className="px-4 py-2.5">{l.kind === "corrective" ? <span className="text-pause">Correctivo</span> : "Preventivo"}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{l.cost ? rd(l.cost) : "—"}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{l.downtime_hours ? `${Number(l.downtime_hours)} h` : "—"}</td>
                    <td className="px-4 py-2.5">{l.by}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <Modal open={dlg?.mode === "task"} onClose={() => setDlg(null)} title="Nueva tarea periódica">
        <TaskForm printers={printers} onDone={() => done("Tarea creada")} />
      </Modal>
      <Modal open={dlg?.mode === "log"} onClose={() => setDlg(null)} title="Registrar mantenimiento">
        {dlg?.mode === "log" && <LogForm printers={printers} tasks={tasks ?? []} task={dlg.task} onDone={() => done("Mantenimiento registrado")} />}
      </Modal>
    </div>
  );
}

function TaskForm({ printers, onDone }: { printers: Printer[]; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      await api("/maintenance/tasks", { json: { printer_id: f.get("printer_id"), name: f.get("name"),
        interval_days: Number(f.get("interval_days")), instructions: String(f.get("instructions") ?? "") || null } });
      onDone();
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo crear"); }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Máquina">
        <select name="printer_id" required className={inputCls}>{printers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      </Field>
      <Field label="Tarea"><input name="name" required minLength={2} maxLength={120} placeholder="Limpiar boquilla" className={inputCls} /></Field>
      <Field label="Cada cuántos días"><input name="interval_days" type="number" required min={1} max={3650} defaultValue={30} className={inputCls} /></Field>
      <Field label="Instrucciones (opcional)"><textarea name="instructions" rows={3} maxLength={4000} className={inputCls} /></Field>
      {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
      <div className="flex justify-end"><Button type="submit" variant="primary">Crear tarea</Button></div>
    </form>
  );
}

function LogForm({ printers, tasks, task, onDone }: { printers: Printer[]; tasks: MaintenanceTask[]; task?: MaintenanceTask; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [printer, setPrinter] = useState(task?.printer_id ?? printers[0]?.id ?? "");
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const v = (k: string) => { const x = String(f.get(k) ?? "").trim().replace(",", "."); return x === "" ? null : x; };
    const date = v("done_at");
    try {
      await api("/maintenance/logs", { json: { printer_id: printer, task_id: v("task_id"), kind: f.get("kind"),
        summary: f.get("summary"), notes: v("notes"), cost: v("cost"), downtime_hours: v("downtime"),
        done_at: date ? new Date(date).toISOString() : null } });
      onDone();
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo registrar"); }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Máquina">
          <select value={printer} onChange={(e) => setPrinter(e.target.value)} required className={inputCls}>
            {printers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
        <Field label="Tarea que cumple">
          <select name="task_id" defaultValue={task?.id ?? ""} className={inputCls}>
            <option value="">Ninguna (trabajo suelto)</option>
            {tasks.filter((t) => t.printer_id === printer).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Qué se hizo"><input name="summary" required minLength={2} maxLength={200} defaultValue={task?.name ?? ""} className={inputCls} /></Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Tipo">
          <select name="kind" defaultValue="preventive" className={inputCls}>
            <option value="preventive">Preventivo</option><option value="corrective">Correctivo (avería)</option>
          </select>
        </Field>
        <Field label="Costo RD$ (opcional)"><input name="cost" inputMode="decimal" className={inputCls} /></Field>
        <Field label="Horas parada (opcional)"><input name="downtime" inputMode="decimal" className={inputCls} /></Field>
      </div>
      <Field label="Cuándo" hint="Vacío = ahora."><input name="done_at" type="datetime-local" className={inputCls} /></Field>
      <Field label="Notas (opcional)"><textarea name="notes" rows={3} maxLength={4000} className={inputCls} /></Field>
      {error && <p role="alert" className="shake text-sm text-fault">{error}</p>}
      <div className="flex justify-end"><Button type="submit" variant="primary">Registrar</Button></div>
    </form>
  );
}
