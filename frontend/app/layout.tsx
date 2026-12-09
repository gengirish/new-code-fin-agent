import type { Metadata, Viewport } from "next";
import { Newsreader, IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";

import { AppShell } from "@/components/app-shell";
import { Providers } from "@/components/providers";
import { themeInitScript } from "@/lib/theme";

import "./globals.css";
import { envUrl } from "@/lib/env";

const display = Newsreader({
  subsets: ["latin"],
  variable: "--font-display",
  display: "swap",
});

const sans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-sans",
  display: "swap",
});

const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono",
  display: "swap",
});

const siteUrl = envUrl(process.env.NEXT_PUBLIC_SITE_URL, "https://quorum.research");

export const metadata: Metadata = {
  title: {
    default: "Quorum — Defensible investment research",
    template: "%s · Quorum",
  },
  description:
    "AI research team for boutique investment firms. Provenance-first theses, adversarial debate, decision memory, and audit-ready evidence.",
  keywords: [
    "investment research",
    "AI analysts",
    "investment thesis",
    "evidence provenance",
    "decision journal",
    "boutique asset management",
    "LangGraph",
    "audit trail",
    "IC memo",
    "watchlist alerts",
  ],
  authors: [{ name: "Quorum" }],
  creator: "Quorum",
  metadataBase: new URL(siteUrl),
  applicationName: "Quorum",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "Quorum",
  },
  formatDetection: {
    telephone: false,
  },
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  openGraph: {
    type: "website",
    locale: "en_US",
    url: siteUrl,
    siteName: "Quorum",
    title: "Quorum — Defensible investment research",
    description:
      "AI research team that shows its evidence, debates itself, remembers every call, and proves whether it was right.",
  },
  twitter: {
    card: "summary_large_image",
    title: "Quorum — Defensible investment research",
    description:
      "Provenance-first investment theses with adversarial debate and decision memory for boutique firms.",
    creator: "@quorumresearch",
  },
  robots: {
    index: true,
    follow: true,
  },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#080a0f" },
    { media: "(prefers-color-scheme: light)", color: "#faf8f4" },
  ],
  colorScheme: "light dark",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      data-color-theme="dark"
      data-color-theme-preference="system"
      suppressHydrationWarning
      className={`${display.variable} ${sans.variable} ${mono.variable}`}
    >
      <head>
        {/* Resolve the theme before first paint so the page never flashes. */}
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-screen font-sans">
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
