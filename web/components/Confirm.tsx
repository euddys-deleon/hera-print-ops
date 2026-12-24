"use client";

import { createContext, useCallback, useContext, useRef, useState } from "react";
import { Button, Modal } from "@/components/ui";

type Ask = { title: string; body?: string; action: string; danger?: boolean };
const Ctx = createContext<(a: Ask) => Promise<boolean>>(async () => false);

/** Pide confirmación con el mismo diálogo en toda la aplicación: `if (!(await confirm({…}))) return;` */
export const useConfirm = () => useContext(Ctx);

export function ConfirmProvider({ children }: { children: React.ReactNode }) {
  const [ask, setAsk] = useState<Ask | null>(null);
  const answer = useRef<((v: boolean) => void) | null>(null);
  const confirm = useCallback((a: Ask) => new Promise<boolean>((resolve) => {
    answer.current?.(false);
    answer.current = resolve;
    setAsk(a);
  }), []);
  const close = (v: boolean) => { answer.current?.(v); answer.current = null; setAsk(null); };
  return (
    <Ctx.Provider value={confirm}>
      {children}
      <Modal open={ask !== null} onClose={() => close(false)} title={ask?.title ?? ""} size="sm">
        {ask?.body && <p className="text-pla-dim">{ask.body}</p>}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <Button autoFocus onClick={() => close(false)}>Volver</Button>
          <Button variant={ask?.danger === false ? "primary" : "danger"} onClick={() => close(true)}>{ask?.action}</Button>
        </div>
      </Modal>
    </Ctx.Provider>
  );
}
