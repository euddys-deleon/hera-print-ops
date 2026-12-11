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

function messageOf(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  if (Array.isArray(detail) && detail[0]?.msg) {
    const d = detail[0] as { loc?: string[]; msg: string };
    return `${d.loc?.slice(1).join(".") ?? "campo"}: ${d.msg}`;
  }
  return fallback;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const method = (init.method ?? (init.json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers = new Headers(init.headers);
  if (init.json !== undefined) headers.set("content-type", "application/json");
  if (method !== "GET") headers.set("x-csrf-token", csrf());
  const res = await fetch(`/api${path}`, {
    ...init,
    method,
    headers,
    body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    // 5xx sin cuerpo JSON de HERA: el servicio de la API no responde (p. ej. despliegue solo web).
    const fallback = res.status >= 500 && !body
      ? "El servidor de HERA no está disponible. Este despliegue no tiene la API conectada."
      : `Error ${res.status}`;
    throw new ApiError(res.status, messageOf(detail, fallback), detail);
  }
  return body as T;
}
