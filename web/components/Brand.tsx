/*
  Logotipo y símbolo de HERA. La imagen la pone la hoja de estilos (.brand-logo, .brand-symbol),
  de modo que una temporada la cambia sin tocar componentes y solo se descarga la versión en uso.
*/
export function BrandLogo({ className = "" }: { className?: string }) {
  return <span role="img" aria-label="HERA" className={`brand-logo block ${className}`} />;
}

/** Espera de la aplicación: el símbolo de la marca sobre capas que se van depositando. */
export function BrandLoading({ text = "Abriendo HERA…" }: { text?: string }) {
  return (
    <div className="grid min-h-dvh place-items-center" role="status">
      <div className="flex flex-col items-center">
        <span className="brand-symbol block w-20" aria-hidden />
        <span className="loading-layers mt-5" aria-hidden><i /><i /><i /><i /></span>
        <p className="mt-4 text-sm text-pla-dim">{text}</p>
      </div>
    </div>
  );
}
