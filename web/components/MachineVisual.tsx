import PrinterFigure from "@/components/PrinterFigure";
import type { Printer } from "@/lib/types";

/*
  Foto real de cada equipo con una capa animada dentro de su área de trabajo.
  La animación es un reflejo del estado que informa la máquina, nunca un adorno:
  - solo se mueve cuando el estado es "printing";
  - la pieza crece con el avance real (`progress`) de la última lectura;
  - en pausa se congela; sin conexión verificada la foto se atenúa.
  Si el modelo no tiene foto, se usa el dibujo vectorial genérico.
*/

type Box = { x: number; y: number; w: number; h: number }; // en píxeles de la foto

type Photo = {
  src: string;
  w: number;
  h: number;
  kind: "fdm" | "laser";
  area: Box;          // cámara de impresión o área de grabado
  bedY?: number;      // altura de la superficie de la cama (FDM)
  partW?: number;     // ancho de la pieza dibujada (FDM)
};

// Coordenadas medidas sobre cada foto recortada en /public/equipos.
const PHOTOS: { match: RegExp; photo: Photo }[] = [
  {
    match: /adventurer\s*5m\s*pro|ad5m\s*pro|5m\s*pro/i,
    photo: { src: "/equipos/adventurer-5m-pro.png", w: 235, h: 275, kind: "fdm",
      area: { x: 24, y: 63, w: 183, h: 168 }, bedY: 213, partW: 52 },
  },
  {
    match: /creator\s*5/i,
    photo: { src: "/equipos/creator-5-pro.png", w: 287, h: 395, kind: "fdm",
      area: { x: 29, y: 174, w: 187, h: 190 }, bedY: 350, partW: 54 },
  },
  {
    match: /alpha\s*mk\s*2|algolaser/i,
    photo: { src: "/equipos/alpha-mk2.png", w: 439, h: 203, kind: "laser",
      area: { x: 150, y: 78, w: 236, h: 63 } },
  },
];

export function photoFor(p: Pick<Printer, "manufacturer" | "model">): Photo | null {
  const text = `${p.manufacturer} ${p.model}`;
  return PHOTOS.find((e) => e.match.test(text))?.photo ?? null;
}

const ACTIVE = ["printing", "paused", "preparing", "finishing", "completed"];
const DIM = ["unverified", "offline", "inactive", "unknown"];

export default function MachineVisual({ printer, channelColors = [] }: { printer: Printer; channelColors?: string[] }) {
  const photo = photoFor(printer);
  if (!photo) return <PrinterFigure printer={printer} />;

  const state = printer.display_state;
  const snap = printer.last_snapshot;
  const live = ACTIVE.includes(state);
  const progress = live && snap?.progress != null ? Math.min(Math.max(snap.progress, 0), 1) : 0;
  const printing = state === "printing";
  const dim = DIM.includes(state);
  const label = live && snap?.progress != null
    ? `${printer.name}: ${Math.round(progress * 100)} % ${photo.kind === "laser" ? "grabado" : "impreso"}${state === "paused" ? ", en pausa" : ""}`
    : `${printer.name}: ${printer.manufacturer} ${printer.model}, sin trabajo en curso`;

  return (
    <figure className="relative w-full select-none" role="img" aria-label={label}>
      {/* eslint-disable-next-line @next/next/no-img-element -- imagen local, sin optimizador en instalación on-premise */}
      <img src={photo.src} alt="" width={photo.w} height={photo.h} draggable={false}
        className={`block h-auto w-full transition-[filter,opacity] duration-500 ${dim ? "opacity-55 grayscale-[0.5]" : ""}`} />
      {live && (
        <svg viewBox={`0 0 ${photo.w} ${photo.h}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
          {photo.kind === "fdm"
            ? <FdmLayer photo={photo} id={printer.id} progress={progress} state={state} colors={channelColors} />
            : <LaserLayer photo={photo} id={printer.id} progress={progress} state={state} />}
        </svg>
      )}
      {printing && <span className="sr-only">Animación: la máquina está trabajando</span>}
    </figure>
  );
}

function FdmLayer({ photo, id, progress, state, colors }:
  { photo: Photo; id: string; progress: number; state: string; colors: string[] }) {
  const a = photo.area;
  const bedY = photo.bedY!;
  const partW = photo.partW!;
  const maxH = (bedY - a.y) * 0.5;
  const partH = Math.max(progress * maxH, state === "printing" ? 1.5 : 0);
  const cx = a.x + a.w / 2;
  const partX = cx - partW / 2;
  const top = bedY - partH;
  const printing = state === "printing";
  const paused = state === "paused";
  const stripes = colors.length > 0 ? colors : ["var(--color-accent)", "var(--color-accent-deep)"];
  const layer = 2.2;

  return (
    <g>
      <defs>
        <radialGradient id={`glow-${id}`} cx="50%" cy="85%" r="70%">
          <stop offset="0%" stopColor={paused ? "var(--color-pause)" : "var(--color-accent)"} stopOpacity="0.28" />
          <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0" />
        </radialGradient>
        <pattern id={`layers-${id}`} width="8" height={layer * stripes.length} patternUnits="userSpaceOnUse"
          patternTransform={`translate(0 ${bedY})`}>
          {stripes.map((c, i) => (
            <rect key={i} y={i * layer} width="8" height={layer} fill={c} />
          ))}
          <rect width="8" height="0.5" fill="#000" opacity="0.25" />
        </pattern>
        <clipPath id={`chamber-${id}`}><rect x={a.x} y={a.y} width={a.w} height={a.h} /></clipPath>
      </defs>
      <g clipPath={`url(#chamber-${id})`}>
        {/* luz de la cámara encendida mientras hay trabajo */}
        <rect x={a.x} y={a.y} width={a.w} height={a.h} fill={`url(#glow-${id})`} />
        {/* pieza: crece con el avance real */}
        {partH > 0 && (
          <rect x={partX} y={top} width={partW} height={partH} rx="1" fill={`url(#layers-${id})`}
            opacity={paused ? 0.7 : 0.95} />
        )}
        {/* pórtico a la altura de la capa actual */}
        {state !== "completed" && (
          <g>
            <rect x={a.x + 4} y={top - 22} width={a.w - 8} height="3" rx="1" fill="#0d0d10" opacity="0.75" />
            <g className={printing ? "toolhead-travel" : undefined}
              style={{ ["--travel" as string]: `${partW - 8}px`, transform: printing ? undefined : `translateX(${partW / 2 - 4}px)` }}>
              <g transform={`translate(${partX - 8} ${top - 27})`}>
                <rect width="24" height="18" rx="3" fill="#1b1b20" stroke={paused ? "var(--color-pause)" : "var(--color-accent-soft)"} strokeWidth="1" />
                <rect x="4" y="4" width="16" height="3" rx="1" fill={paused ? "var(--color-pause)" : "var(--color-accent)"} opacity="0.9" />
                <path d="M9 18h6l-3 5z" fill="#c9c9cf" />
                {printing && (
                  <>
                    <circle cx="12" cy="24.5" r="2.6" fill="var(--color-accent)" className="nozzle-glow" />
                    <rect x="2" y="25.6" width="10" height="1.4" rx="0.7" fill="var(--color-accent-soft)" opacity="0.9" />
                  </>
                )}
              </g>
            </g>
          </g>
        )}
      </g>
    </g>
  );
}

function LaserLayer({ photo, id, progress, state }: { photo: Photo; id: string; progress: number; state: string }) {
  const a = photo.area;
  const printing = state === "printing";
  const paused = state === "paused";
  const doneH = a.h * progress;
  return (
    <g>
      <defs>
        <pattern id={`burn-${id}`} width="3" height="2" patternUnits="userSpaceOnUse">
          <rect width="3" height="1" fill="#7a3b16" opacity="0.85" />
        </pattern>
        <clipPath id={`work-${id}`}><rect x={a.x} y={a.y} width={a.w} height={a.h} /></clipPath>
      </defs>
      <g clipPath={`url(#work-${id})`}>
        {/* zona ya grabada: proporcional al avance real */}
        <rect x={a.x + a.w * 0.2} y={a.y + 6} width={a.w * 0.6} height={Math.max(doneH - 6, 0)} fill={`url(#burn-${id})`} />
        {printing && (
          <g className="laser-raster-y" style={{ ["--rows" as string]: `${a.h - 14}px` }}>
            <g className="laser-raster-x" style={{ ["--cols" as string]: `${a.w * 0.6}px` }}>
              <circle cx={a.x + a.w * 0.2} cy={a.y + 7} r="5" fill="#ff3b3b" opacity="0.35" />
              <circle cx={a.x + a.w * 0.2} cy={a.y + 7} r="1.8" fill="#ffe1e1" />
            </g>
          </g>
        )}
        {paused && <rect x={a.x} y={a.y} width={a.w} height={a.h} fill="var(--color-pause)" opacity="0.08" />}
      </g>
    </g>
  );
}
