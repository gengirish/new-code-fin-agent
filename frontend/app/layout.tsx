import type { Metadata } from "next";
import { Newsreader, IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";

import { AppShell } from "@/components/app-shell";
import { Providers } from "@/components/providers";

import "./globals.css";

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

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL ?? "https://quorum.research";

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

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${sans.variable} ${mono.variable}`}>
      <body className="min-h-screen font-sans">
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
