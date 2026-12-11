"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { PrinterDetail, PrinterForm, useSpoolColors } from "@/components/PrinterDetail";
import { Modal, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import type { Printer } from "@/lib/types";

export default function PrinterPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [printer, setPrinter] = useState<Printer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const spoolColors = useSpoolColors();

  const load = useCallback(() => {
    api<Printer>(`/printers/${id}`).then(setPrinter).catch((e) => setError(e.message));
  }, [id]);
  useEffect(load, [load]);

  return (
    <div className="max-w-5xl">
      <Link href="/impresoras" className="text-sm text-pla-dim hover:text-pla">← Todas las impresoras</Link>
      <div className="mt-4">
        {error ? <Notice kind="error">{error}</Notice>
          : !printer ? <p className="text-pla-dim" aria-busy="true">Cargando impresora…</p>
          : <PrinterDetail printer={printer} spoolColors={spoolColors} onChange={load}
              onEdit={() => setEditing(true)} onDeactivated={() => router.push("/impresoras")} />}
      </div>
      <Modal open={editing} onClose={() => setEditing(false)} title={printer ? `Editar ${printer.name}` : "Editar"}>
        {editing && printer && <PrinterForm printer={printer} onDone={() => { setEditing(false); load(); }} />}
      </Modal>
    </div>
  );
}
