import { type NextRequest, NextResponse } from "next/server";
import { activeSeason, SEASON_COOKIE } from "@/lib/season";

/*
  Resuelve la temporada al atender cada visita, no al compilar: el cambio de fecha o de
  HERA_SEASON se aplica sin volver a construir la web. Los iconos conservan su dirección y
  aquí se sirve la versión de temporada, así que también cambian fuera de la aplicación.
*/
const BRAND_FILES = ["/icono.ico", "/icono-180.png", "/icono-192.png", "/icono-512.png", "/icono-512-mascara.png", "/manifest.webmanifest"];

export function proxy(request: NextRequest) {
  const season = activeSeason(process.env.HERA_SEASON, new Date());
  const path = request.nextUrl.pathname === "/favicon.ico" ? "/icono.ico" : request.nextUrl.pathname;

  if (BRAND_FILES.includes(path)) {
    const res = NextResponse.rewrite(new URL(`/marca${season ? `/${season}` : ""}${path}`, request.url));
    res.headers.set("Cache-Control", "public, max-age=3600");
    return res;
  }

  const res = NextResponse.next();
  const current = request.cookies.get(SEASON_COOKIE)?.value;
  if (season && current !== season) res.cookies.set(SEASON_COOKIE, season, { path: "/", sameSite: "lax", maxAge: 86_400 });
  if (!season && current) res.cookies.delete(SEASON_COOKIE);
  return res;
}

export const config = {
  matcher: ["/((?!api/|mcp|_next/|marca/|equipos/|\\.well-known/).*)"],
};
