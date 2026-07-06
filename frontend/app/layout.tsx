import { Newsreader, IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";

import { AppSidebar } from "@/components/app-sidebar";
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

export const metadata = {
  title: "Quorum — Defensible investment research",
  description: "AI research team with provenance, debate, and decision memory",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${sans.variable} ${mono.variable}`}>
      <body className="min-h-screen font-sans">
        <Providers>
          <div className="relative min-h-screen">
            <div className="pointer-events-none fixed inset-0 grid-fade opacity-40" aria-hidden />
            <AppSidebar />
            <div className="pl-[260px]">
              <main className="mx-auto min-h-screen max-w-6xl px-6 py-8 lg:px-10 lg:py-10">
                {children}
              </main>
            </div>
          </div>
        </Providers>
      </body>
    </html>
  );
}
