import type { Metadata, Viewport } from "next";
import "@fontsource-variable/archivo/wdth.css";
import { SEASON_BOOT } from "@/lib/season";
import "./globals.css";

// Direcciones fijas: proxy.ts sirve en ellas el icono base o el de temporada.
export const metadata: Metadata = {
  title: { default: "HERA · Operaciones de impresión 3D", template: "%s · HERA" },
  description: "Centro de operaciones del departamento de impresión 3D — SIRYNIX",
  applicationName: "HERA",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [{ url: "/icono.ico", sizes: "16x16 32x32 48x48" }, { url: "/icono-192.png", type: "image/png", sizes: "192x192" }],
    apple: [{ url: "/icono-180.png", sizes: "180x180" }],
  },
  appleWebApp: { capable: true, title: "HERA", statusBarStyle: "black-translucent" },
};

export const viewport: Viewport = { themeColor: "#12071c", colorScheme: "dark" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    // El atributo de temporada lo pone el guion antes de hidratar.
    <html lang="es" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: SEASON_BOOT }} /></head>
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
