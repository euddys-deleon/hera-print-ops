import type { Printer } from "@/lib/types";

/*
  Vista frontal de la máquina. Todo lo que se dibuja sale de datos reales:
  - la pieza crece con `progress` de la última instantánea;
  - la boquilla solo se mueve si la máquina informa "printing";
  - sin conexión verificada, la cámara de impresión se dibuja vacía y punteada.
*/
export default function PrinterFigure({ printer }: { printer: Printer }) {
  const snap = printer.last_snapshot;
  const state = printer.display_state;
  const live = ["printing", "paused", "preparing", "finishing", "completed"].includes(state);
  const progress = live && snap?.progress != null ? snap.progress : 0;
  const printing = state === "printing";
  const dim = ["unverified", "offline", "inactive", "unknown"].includes(state);

  const chamber = { x: 22, y: 22, w: 156, h: 110 };
  const bedY = chamber.y + chamber.h - 14;
  const maxPart = 70;
  const partH = Math.round(maxPart * progress);
  const partTop = bedY - partH;
  const gantryY = live ? partTop - 12 : chamber.y + 18;
  const stroke = dim ? "var(--color-plum-500)" : "var(--color-pla-dim)";

  if (printer.kind === "laser") {
    return (
      <svg viewBox="0 0 200 150" role="img" aria-label={`${printer.name}: grabadora láser`} className="w-full">
        <rect x="16" y="40" width="168" height="84" rx="5" fill="var(--color-plum-850)" stroke={stroke} />
        <rect x="30" y="54" width="140" height="56" fill="none" stroke="var(--color-plum-700)" strokeDasharray="3 3" />
        <rect x="16" y="64" width="168" height="5" fill="var(--color-plum-700)" />
        <rect x="88" y="58" width="16" height="16" rx="2" fill="var(--color-plum-700)" stroke={stroke} />
      </svg>
    );
  }

  return (
    <svg viewBox="0 0 200 170" role="img" className="w-full"
      aria-label={live && snap?.progress != null ? `${printer.name}: ${Math.round(progress * 100)} % impreso` : `${printer.name}: sin trabajo en curso`}>
      <defs>
        <pattern id={`layers-${printer.id}`} width="4" height="3" patternUnits="userSpaceOnUse">
          <rect width="4" height="2" fill="var(--color-accent)" />
          <rect y="2" width="4" height="1" fill="var(--color-accent-deep)" />
        </pattern>
      </defs>
      {/* carcasa */}
      <rect x="10" y="8" width="180" height="150" rx="7" fill="var(--color-plum-850)" stroke={stroke} />
      {/* cámara de impresión */}
      <rect x={chamber.x} y={chamber.y} width={chamber.w} height={chamber.h} rx="3"
        fill="var(--color-plum-950)" stroke={dim ? "var(--color-plum-500)" : "var(--color-plum-700)"}
        strokeDasharray={dim ? "4 3" : undefined} />
      {/* pieza impresa */}
      {partH > 0 && (
        <rect x="76" y={partTop} width="48" height={partH} fill={`url(#layers-${printer.id})`}
          opacity={state === "paused" ? 0.65 : 1} />
      )}
      {/* cama */}
      <rect x="34" y={bedY} width="132" height="5" rx="1" fill="var(--color-plum-700)" />
      {/* pórtico y boquilla */}
      {!dim && (
        <g>
          <rect x={chamber.x + 4} y={gantryY} width={chamber.w - 8} height="5" rx="1" fill="var(--color-plum-700)" />
          <g className={printing ? "nozzle-moving" : undefined} style={{ ["--travel" as string]: "26px" }}>
            <g transform={`translate(${printing ? 74 : 92} ${gantryY - 4})`}>
              <rect width="18" height="13" rx="2" fill="var(--color-plum-800)" stroke={stroke} />
              <path d="M6 13h6l-3 5z" fill={printing ? "var(--color-accent)" : stroke} />
            </g>
          </g>
        </g>
      )}
      {/* panel frontal */}
      <rect x="22" y="140" width="40" height="9" rx="2" fill="var(--color-plum-800)" />
      <circle cx="170" cy="145" r="4" fill={printing ? "var(--color-accent)" : state === "error" ? "var(--color-fault)" : "var(--color-plum-700)"} />
    </svg>
  );
}
