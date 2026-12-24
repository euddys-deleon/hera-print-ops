import type { NextConfig } from "next";

// La web y la API se sirven bajo el mismo origen: /api se reenvía al backend FastAPI.
// Así la cookie de sesión es HttpOnly + SameSite=Strict y no hace falta CORS.
const API_URL = process.env.HERA_API_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  // Solo tiene efecto cuando la web se sirve por HTTPS; por HTTP el navegador la ignora.
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
];

// Las páginas son estáticas, así que los guiones en línea de Next no pueden llevar nonce. Aun con
// 'unsafe-inline', la política impide cargar código, enviar datos o enmarcar la app desde otro sitio.
const dev = process.env.NODE_ENV === "development";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' blob: data:",
  "font-src 'self' data:",
  `connect-src 'self'${dev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  cacheComponents: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
      // Servidor MCP de HERA y sus metadatos de recurso protegido (RFC 9728).
      { source: "/mcp", destination: `${API_URL}/mcp` },
      { source: "/.well-known/oauth-protected-resource/:path*", destination: `${API_URL}/.well-known/oauth-protected-resource/:path*` },
    ];
  },
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // La API responde con sus propias cabeceras (los adjuntos llevan una política más estricta).
      { source: "/((?!api/|mcp).*)", headers: [{ key: "Content-Security-Policy", value: csp }] },
    ];
  },
};

export default nextConfig;
