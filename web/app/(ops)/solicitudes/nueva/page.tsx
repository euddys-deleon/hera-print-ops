"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { bytes, PRIORITY_LABEL } from "@/components/RequestBits";
import { Button, Field, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { today } from "@/lib/format";
import type { PrintRequest, RequestPriority } from "@/lib/types";

const MAX_BYTES = 4_000_000;
const MAX_FILES = 6;
const ACCEPT = ".png,.jpg,.jpeg,.webp,.pdf,.stl,.3mf,.obj,.step,.stp,.gcode,.svg,.dxf";
const COLORS = ["Negro", "Blanco", "Gris", "Rojo", "Azul", "Verde", "Amarillo", "Naranja", "Rosa", "Morado", "Transparente"];
const PRIORITIES: { v: RequestPriority; hint: string }[] = [
  { v: "low", hint: "Sin prisa" },
  { v: "normal", hint: "Lo habitual" },
  { v: "high", hint: "Esta semana" },
  { v: "urgent", hint: "Lo antes posible" },
];

type Pick = { file: File; url: string | null; error: string | null };

export default function NewRequest() {
  const router = useRouter();
  const [files, setFiles] = useState<Pick[]>([]);
  const [over, setOver] = useState(false);
  const [priority, setPriority] = useState<RequestPriority>("normal");
  const [process, setProcess] = useState<"print_3d" | "laser">("print_3d");
  const [laserOp, setLaserOp] = useState<"cut" | "engrave" | "both">("engrave");
  const laser = process === "laser";
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  function add(list: FileList | null) {
    if (!list) return;
    const ext = new Set(ACCEPT.split(","));
    const next = [...files];
    for (const f of Array.from(list)) {
      if (next.length >= MAX_FILES) break;
      const e = `.${f.name.split(".").pop()?.toLowerCase()}`;
      const err = !ext.has(e) ? "Tipo no admitido" : f.size > MAX_BYTES ? `Pesa ${bytes(f.size)}; el máximo es 4 MB` : null;
      next.push({ file: f, url: !err && f.type.startsWith("image/") ? URL.createObjectURL(f) : null, error: err });
    }
    setFiles(next);
  }

  function remove(i: number) {
    const p = files[i];
    if (p.url) URL.revokeObjectURL(p.url);
    setFiles(files.filter((_, j) => j !== i));
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (files.some((f) => f.error)) { setError("Quite los archivos marcados en rojo antes de enviar"); return; }
    const f = new FormData(e.currentTarget);
    const num = (k: string) => (String(f.get(k) ?? "").trim() ? String(f.get(k)).replace(",", ".") : null);
    setError(null);
    setBusy("Enviando la solicitud…");
    let created: string | null = null;
    try {
      const r = await api<PrintRequest>("/requests", {
        json: {
          title: f.get("title"), description: String(f.get("description") ?? "").trim() || null,
          width_mm: num("width"), depth_mm: num("depth"), height_mm: num("height"),
          color: f.get("color"), material: String(f.get("material") ?? "") || null,
          quantity: Number(f.get("quantity")), priority, needed_by: String(f.get("needed_by") ?? "") || null,
          process, laser_operation: laser ? laserOp : null,
        },
      });
      created = r.id;
      for (const [i, p] of files.entries()) {
        setBusy(`Subiendo archivo ${i + 1} de ${files.length}…`);
        await api(`/requests/${r.id}/files?filename=${encodeURIComponent(p.file.name)}`, {
          method: "POST", body: p.file, headers: { "content-type": "application/octet-stream" },
        });
      }
      router.push(`/solicitudes/${r.id}?enviada=1`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "No se pudo enviar la solicitud";
      // La solicitud ya existe: se abre para reintentar el archivo allí, sin duplicarla.
      if (created) router.push(`/solicitudes/${created}?fallo=${encodeURIComponent(msg)}`);
      else { setError(msg); setBusy(null); }
    }
  }

  return (
    <div className="max-w-3xl">
      <Link href="/solicitudes" className="link-underline text-sm text-pla-dim hover:text-accent">← Mis solicitudes</Link>
      <h1 className="h-cond mt-3 text-4xl">Pedir un trabajo</h1>
      <p className="mt-1 text-pla-dim">Cuanto más claro lo describa, antes podremos revisarlo. El taller le confirmará si se puede imprimir.</p>

      <form onSubmit={submit} className="mt-8 space-y-8">
        <section>
          <h2 className="font-semibold">¿Qué tipo de trabajo es?</h2>
          <div className="mt-3 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Tipo de trabajo">
            {([["print_3d", "Impresión 3D", "Una pieza en plástico (PLA, PETG…)"], ["laser", "Corte o grabado láser", "Sobre madera, MDF, acrílico, cuero o cartón"]] as const).map(([v, t, h]) => (
              <button key={v} type="button" role="radio" aria-checked={process === v} onClick={() => setProcess(v)}
                className={`btn rounded-[4px] border px-4 py-3 text-left ${process === v ? "border-accent bg-accent/10" : "border-plum-700 hover:border-plum-500"}`}>
                <span className="block font-medium">{t}</span>
                <span className="text-xs text-pla-dim">{h}</span>
              </button>
            ))}
          </div>
          {laser && (
            <div className="reveal mt-3 flex flex-wrap gap-2" role="radiogroup" aria-label="Operación láser">
              {([["engrave", "Grabar"], ["cut", "Cortar"], ["both", "Cortar y grabar"]] as const).map(([v, t]) => (
                <button key={v} type="button" role="radio" aria-checked={laserOp === v} onClick={() => setLaserOp(v)}
                  className={`btn rounded-[4px] border px-3 py-1.5 text-sm ${laserOp === v ? "border-accent text-pla" : "border-plum-700 text-pla-dim"}`}>{t}</button>
              ))}
            </div>
          )}
        </section>

        <section className="space-y-4">
          <Field label="¿Qué necesita?">
            <input name="title" required minLength={3} maxLength={160} placeholder="Ej.: Soporte de pared para router" className={inputCls} />
          </Field>
          <Field label="Detalles" hint="Uso de la pieza, si debe encajar con algo, acabado, etc.">
            <textarea name="description" rows={4} maxLength={4000} className={inputCls} />
          </Field>
        </section>

        <section>
          <h2 className="font-semibold">Imagen o archivo</h2>
          <p className="text-sm text-pla-dim">Foto, boceto, modelo 3D o diseño (PDF para láser). PNG, JPG, WEBP, PDF, STL, 3MF, OBJ, STEP, GCODE, SVG o DXF; hasta 4 MB cada uno y {MAX_FILES} en total.</p>
          <div
            className="drop-zone mt-3 grid place-items-center rounded-[6px] border-2 border-dashed border-plum-700 px-4 py-8 text-center"
            data-over={over}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}
          >
            <p className="text-pla-dim">Arrastre los archivos aquí o</p>
            <Button type="button" className="mt-2" onClick={() => input.current?.click()} disabled={files.length >= MAX_FILES}>
              Elegir archivos
            </Button>
            <input ref={input} type="file" multiple accept={ACCEPT} className="sr-only" tabIndex={-1}
              onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          </div>
          {files.length > 0 && (
            <ul className="mt-3 grid gap-2 sm:grid-cols-2">
              {files.map((p, i) => (
                <li key={i} className={`reveal flex items-center gap-3 rounded-[4px] border p-2 ${p.error ? "border-fault/60" : "border-plum-700"}`}>
                  {p.url
                    // eslint-disable-next-line @next/next/no-img-element
                    ? <img src={p.url} alt="" className="h-12 w-12 rounded-[3px] object-cover" />
                    : <span className="grid h-12 w-12 place-items-center rounded-[3px] bg-plum-850 text-xs uppercase text-plum-400">{p.file.name.split(".").pop()}</span>}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{p.file.name}</span>
                    <span className={`text-xs ${p.error ? "text-fault" : "text-plum-400"}`}>{p.error ?? bytes(p.file.size)}</span>
                  </span>
                  <button type="button" onClick={() => remove(i)} className="px-2 text-plum-400 hover:text-fault" aria-label={`Quitar ${p.file.name}`}>✕</button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section>
          <h2 className="font-semibold">Medidas aproximadas</h2>
          <p className="text-sm text-pla-dim">En milímetros. Deje en blanco lo que no sepa.</p>
          <div className="mt-3 grid grid-cols-3 gap-3">
            <Field label="Ancho"><input name="width" inputMode="decimal" pattern="[0-9]+([.,][0-9])?" className={inputCls} /></Field>
            <Field label="Fondo"><input name="depth" inputMode="decimal" pattern="[0-9]+([.,][0-9])?" className={inputCls} /></Field>
            <Field label="Alto"><input name="height" inputMode="decimal" pattern="[0-9]+([.,][0-9])?" className={inputCls} /></Field>
          </div>
        </section>

        <section className="grid gap-4 sm:grid-cols-3">
          <Field label="Color">
            <input key={process} name="color" required list="hera-colores" maxLength={80} placeholder={laser ? "Natural" : "Negro"} defaultValue={laser ? "Natural" : ""} className={inputCls} />
            <datalist id="hera-colores">{COLORS.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
          <Field label="Material" hint="Si no lo sabe, el taller lo elige.">
            <select key={process} name="material" className={inputCls} defaultValue="">
              <option value="">Que decida el taller</option>
              {(laser ? ["MDF 3 mm", "Madera", "Acrílico", "Cuero", "Cartón"] : ["PLA", "PETG", "ABS", "ASA", "TPU (flexible)"]).map((m) => <option key={m}>{m}</option>)}
            </select>
          </Field>
          <Field label="Cantidad">
            <input name="quantity" type="number" required min={1} max={10000} defaultValue={1} className={inputCls} />
          </Field>
        </section>

        <section>
          <h2 className="font-semibold">Prioridad</h2>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Prioridad">
            {PRIORITIES.map((p) => (
              <button key={p.v} type="button" role="radio" aria-checked={priority === p.v} onClick={() => setPriority(p.v)}
                className={`btn rounded-[4px] border px-3 py-2.5 text-left ${priority === p.v ? "border-accent bg-accent/10" : "border-plum-700 hover:border-plum-500"}`}>
                <span className="block font-medium">{PRIORITY_LABEL[p.v]}</span>
                <span className="text-xs text-pla-dim">{p.hint}</span>
              </button>
            ))}
          </div>
          <Field label="¿Para cuándo lo necesita? (opcional)" className="mt-4 max-w-xs">
            <input name="needed_by" type="date" min={today()} className={inputCls} />
          </Field>
        </section>

        {error && <p role="alert" className="shake text-fault">{error}</p>}
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" variant="primary" disabled={!!busy} className="px-6 py-2.5">
            {busy ? <span className="flex items-center gap-2"><span className="spinner" aria-hidden />{busy}</span> : "Enviar solicitud"}
          </Button>
          <p className="text-sm text-plum-400">La verá enseguida en «Mis solicitudes» con su posición en la cola.</p>
        </div>
      </form>
    </div>
  );
}
