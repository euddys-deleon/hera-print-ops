import type { NextConfig } from "next";

// La web y la API se sirven bajo el mismo origen: /api se reenvía al backend FastAPI.
// Así la cookie de sesión es HttpOnly + SameSite=Strict y no hace falta CORS.
const API_URL = process.env.HERA_API_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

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
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
