"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import MachineVisual from "@/components/MachineVisual";
import { channelColorsOf, PrinterForm, useSpoolColors } from "@/components/PrinterDetail";
import { can, useSession } from "@/components/Shell";
import { Button, Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { stateOf } from "@/lib/format";
import type { Printer } from "@/lib/types";

export default function Printers() {
  const session = useSession();
  const [printers, setPrinters] = useState<Printer[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spoolColors = useSpoolColors();

  const load = useCallback(() => {
    api<Printer[]>("/printers").then(setPrinters).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  if (error) return <Notice kind="error">{error}</Notice>;

  return (
    <div className="max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="h-cond text-4xl">Centro de impresoras</h1>
        {can(session, "printers:manage") && <Button variant="primary" onClick={() => setAdding(true)}>Registrar impresora</Button>}
      </header>

      {!printers ? (
        <p className="mt-8 text-pla-dim" aria-busy="true">Cargando impresoras…</p>
      ) : printers.length === 0 ? (
        <div className="mt-10 max-w-lg border-t border-plum-700 pt-6">
          <p className="h-cond text-2xl">Aún no hay impresoras</p>
          <p className="mt-2 text-pla-dim">
            Registre la Adventurer 5M Pro con su IP, número de serie y check code (pantalla de red de la impresora) y pruebe la conexión.
          </p>
        </div>
      ) : (
        <ul className="mt-8 grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {printers.map((p) => {
            const st = stateOf(p.display_state);
            return (
              <li key={p.id}>
                <Link href={`/impresoras/${p.id}`}
                  className="group flex h-full flex-col rounded-[6px] border border-plum-700 bg-plum-900 p-5 transition-colors hover:border-accent focus-visible:border-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                  <div className="flex flex-1 items-center justify-center">
                    <div className="w-full max-w-[15rem]">
                      <MachineVisual printer={p} channelColors={channelColorsOf(p, spoolColors)} />
                    </div>
                  </div>
                  <div className="mt-4 flex items-center justify-between gap-3">
                    <h2 className="h-cond min-w-0 truncate text-2xl group-hover:text-accent">{p.name}</h2>
                    <span className={`shrink-0 rounded-[3px] border px-2 py-0.5 text-sm ${st.tone}`}>{st.label}</span>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      <Modal open={adding} onClose={() => setAdding(false)} title="Registrar impresora">
        {adding && <PrinterForm onDone={() => { setAdding(false); load(); }} />}
      </Modal>
    </div>
  );
}
