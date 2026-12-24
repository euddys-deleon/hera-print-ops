const num = new Intl.NumberFormat("es-DO", { maximumFractionDigits: 1 });
const money = new Intl.NumberFormat("es-DO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const grams = (v: string | number | null | undefined) =>
  v === null || v === undefined ? "—" : `${num.format(Number(v))} g`;

const kgFmt = new Intl.NumberFormat("es-DO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const kg = (v: string | number) => {
  const n = Number(v);
  return n >= 1000 ? `${kgFmt.format(n / 1000)} kg` : grams(n);
};

export const rd = (v: string | number) => `RD$ ${money.format(Number(v))}`;

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "nunca";
  return new Intl.DateTimeFormat("es-DO", { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
}

// Estados que ve el responsable. "unverified" es honesto: sin prueba no hay "disponible".
export const STATE: Record<string, { label: string; tone: string }> = {
  available: { label: "Disponible", tone: "text-ok border-ok/50" },
  preparing: { label: "Preparando", tone: "text-accent border-accent/50" },
  printing: { label: "Imprimiendo", tone: "text-accent border-accent" },
  paused: { label: "Pausada", tone: "text-pause border-pause/60" },
  finishing: { label: "Finalizando", tone: "text-accent border-accent/50" },
  completed: { label: "Completada", tone: "text-ok border-ok/50" },
  error: { label: "Error", tone: "text-fault border-fault/60" },
  offline: { label: "Sin conexión", tone: "text-plum-400 border-plum-500" },
  maintenance: { label: "Mantenimiento", tone: "text-service border-service/60" },
  unverified: { label: "Conexión sin probar", tone: "text-plum-400 border-dashed border-plum-500" },
  manual: { label: "Control manual", tone: "text-pla-dim border-plum-500" },
  inactive: { label: "Desactivada", tone: "text-plum-500 border-plum-700" },
  unknown: { label: "Estado desconocido", tone: "text-pause border-pause/60" },
};

export const stateOf = (s: string) => STATE[s] ?? STATE.unknown;

export const CONNECTION: Record<string, string> = {
  unknown: "Sin probar",
  online: "En línea",
  offline: "Sin respuesta",
  auth_error: "Serie o check code incorrecto",
  lan_mode_required: "Requiere modo solo LAN",
  error: "Error de comunicación",
  not_applicable: "No aplica (manual)",
};

export const CAPABILITY: Record<string, string> = {
  status_read: "Leer estado",
  temperature_read: "Temperaturas",
  camera_stream: "Cámara",
  file_upload: "Subir archivo",
  start_print: "Iniciar",
  pause_resume: "Pausar / reanudar",
  cancel: "Cancelar",
  multi_material: "Multimaterial",
};

export const CAP_STATE: Record<string, string> = {
  declared: "según documentación, sin probar",
  verified: "verificada en esta máquina",
  failed: "falló la prueba",
  unsupported: "no disponible",
};

export const MOVEMENT: Record<string, string> = {
  receipt: "Entrada",
  consumption: "Consumo",
  adjustment: "Ajuste",
  loss: "Pérdida",
  waste: "Desperdicio",
  recovery: "Recuperado",
};

/** Fecha de hoy en el taller (AAAA-MM-DD), para límites de campos de fecha. */
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Santo_Domingo" }).format(new Date());

/** Una fecha sin hora (AAAA-MM-DD) tal cual, sin desplazarla por la zona horaria. */
export const day = (iso: string) => new Date(`${iso}T12:00`).toLocaleDateString("es-DO");
