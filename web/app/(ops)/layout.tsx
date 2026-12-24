import { Suspense } from "react";
import { BrandLoading } from "@/components/Brand";
import Shell from "@/components/Shell";

// Las rutas con parámetros (p. ej. /impresoras/[id]) leen la URL en el cliente: se transmiten tras el prerender.
export default function OpsLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<BrandLoading />}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
