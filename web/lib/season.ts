/*
  Temporadas: una capa opcional sobre el tema base de HERA.

  Quién decide: `proxy.ts` lee HERA_SEASON en cada visita y deja la cookie `hera_temporada`.
    HERA_SEASON=auto     (por defecto) activa la temporada según la fecha en Santo Domingo
    HERA_SEASON=off      tema base siempre
    HERA_SEASON=navidad  Navidad siempre (para revisarla fuera de fecha)
  Qué cambia: <html data-temporada="navidad">. Colores en app/temporadas/navidad.css, imágenes
  en public/marca/navidad y los pocos componentes que consultan useSeason().
  Cada persona puede quitar los adornos en su navegador sin afectar a los demás.
*/

export type Season = "navidad";

export const SEASON_COOKIE = "hera_temporada";
export const SEASON_OFF_KEY = "hera:temporada";
const TIME_ZONE = "America/Santo_Domingo";

function monthDay(at: Date): [number, number] {
  const p = new Intl.DateTimeFormat("en-US", { timeZone: TIME_ZONE, month: "numeric", day: "numeric" }).formatToParts(at);
  const n = (t: string) => Number(p.find((x) => x.type === t)?.value);
  return [n("month"), n("day")];
}

/** Del 1 de diciembre al Día de Reyes (6 de enero), incluidos. */
const inChristmas = (m: number, d: number) => m === 12 || (m === 1 && d <= 6);

export function activeSeason(mode: string | undefined, at: Date): Season | null {
  const v = (mode ?? "auto").trim().toLowerCase();
  if (v === "navidad") return "navidad";
  if (v !== "auto" && v !== "") return null;
  return inChristmas(...monthDay(at)) ? "navidad" : null;
}

/** Saludo del día para la temporada activa. */
export function seasonGreeting(at: Date): string {
  const [m, d] = monthDay(at);
  if (m === 12 && d === 24) return "Feliz Nochebuena de parte de SIRYNIX.";
  if (m === 12 && d === 25) return "Feliz Navidad de parte de SIRYNIX.";
  if (m === 12 && d === 31) return "Que termine bien el año.";
  if (m === 1 && d === 1) return "Feliz Año Nuevo de parte de SIRYNIX.";
  if (m === 1 && d <= 6) return "Feliz comienzo de año.";
  return "Felices fiestas de parte de SIRYNIX.";
}

// Se ejecuta antes de pintar: evita que se vea un instante el tema base y luego cambie.
export const SEASON_BOOT = `try{var c=document.cookie.match(/(?:^|; )${SEASON_COOKIE}=([a-z]+)/);`
  + `if(c&&localStorage.getItem("${SEASON_OFF_KEY}")!=="off")document.documentElement.dataset.temporada=c[1]}catch(e){}`;
