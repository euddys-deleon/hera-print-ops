import { Suspense } from "react";
import Shell from "@/components/Shell";

// Las rutas con parámetros (p. ej. /impresoras/[id]) leen la URL en el cliente: se transmiten tras el prerender.
export default function OpsLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<p className="p-10 text-pla-dim" aria-busy="true">Cargando…</p>}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
