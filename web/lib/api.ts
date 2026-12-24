// Cliente de la API de HERA. Mismo origen: la cookie de sesión viaja sola y
// las peticiones que modifican datos llevan el token CSRF (doble envío).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail?: unknown,
  ) {
    super(message);
  }
}

function csrf(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(/(?:^|;\s*)hera_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

// Nombres de los campos tal como aparecen en los formularios.
const FIELD: Record<string, string> = {
  title: "Qué necesita", color: "Color", color_name: "Color", description: "Detalles", quantity: "Cantidad", needed_by: "Fecha",
  width_mm: "Ancho", depth_mm: "Fondo", height_mm: "Alto", email: "Correo", password: "Contraseña", new_password: "Nueva contraseña",
  full_name: "Nombre", company: "Empresa", job_title: "Puesto", department: "Departamento", name: "Nombre", brand: "Marca",
  grams: "Gramos", actual_grams: "Gramos", gross_weight_g: "Peso bruto", purchase_price: "Precio", initial_net_weight_g: "Filamento inicial",
  empty_spool_weight_g: "Bobina vacía", low_stock_threshold_g: "Alerta", min_stock_g: "Existencia mínima", ip_address: "IP",
  port: "Puerto", code: "Código", interval_days: "Días", cost: "Costo", base_url: "Dirección", check_code: "Check code",
  serial_number: "Número de serie", internal_priority: "Prioridad interna", machine_hour_rate: "Hora de impresora",
  laser_hour_rate: "Hora de láser", labor_hour_rate: "Hora de trabajo", overhead_pct: "Gastos generales",
};

type Invalid = { type?: string; loc?: (string | number)[]; msg: string; ctx?: Record<string, unknown> };

/** La validación de la API llega en inglés técnico: se dice en español y con el nombre del campo. */
function invalidText(d: Invalid): string {
  const c = d.ctx ?? {};
  const why: Record<string, string> = {
    missing: "es obligatorio",
    string_too_short: Number(c.min_length) > 1 ? `necesita al menos ${c.min_length} caracteres` : "es obligatorio",
    string_too_long: `admite hasta ${c.max_length} caracteres`,
    greater_than: `debe ser mayor que ${c.gt}`,
    greater_than_equal: `debe ser ${c.ge} o más`,
    less_than: `debe ser menor que ${c.lt}`,
    less_than_equal: `debe ser ${c.le} o menos`,
    decimal_max_places: `admite hasta ${c.decimal_places} decimales`,
    decimal_parsing: "debe ser un número", int_parsing: "debe ser un número entero", int_from_float: "debe ser un número entero",
    string_type: "es obligatorio", decimal_type: "es obligatorio", int_type: "es obligatorio",
    date_from_datetime_parsing: "no es una fecha válida", string_pattern_mismatch: "tiene caracteres no admitidos",
  };
  const key = d.loc?.slice(1).filter((x) => typeof x === "string").at(-1) as string | undefined;
  const field = key ? FIELD[key] ?? key : "";
  const own = d.msg.replace(/^Value error, /, "");
  if (key === "email" && d.type === "value_error") return "Correo: no es una dirección válida";
  const reason = (d.type && why[d.type]) || own;
  return field ? `${field}: ${reason}` : reason;
}

function messageOf(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return invalidText(detail[0] as Invalid);
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

/** Aviso de que la sesión dejó de valer en mitad del trabajo; lo atiende Shell. */
export const SESSION_LOST = "hera:sesion-perdida";

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const method = (init.method ?? (init.json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers = new Headers(init.headers);
  if (init.json !== undefined) headers.set("content-type", "application/json");
  if (method !== "GET") headers.set("x-csrf-token", csrf());
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      method,
      headers,
      body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "Sin conexión con HERA. Revise la red e inténtelo de nuevo.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event(SESSION_LOST));
    const detail = body?.detail;
    // 5xx sin cuerpo JSON de HERA: el servicio de la API no responde (p. ej. despliegue solo web).
    const fallback = res.status >= 500 && !body
      ? "El servidor de HERA no responde. Inténtelo en un momento o avise a soporte@sirynix.com."
      : `Error ${res.status}`;
    throw new ApiError(res.status, messageOf(detail, fallback), detail);
  }
  return body as T;
}
