import "./globals.css";

import { Nav } from "@/components/nav";
import { Providers } from "@/components/providers";

export const metadata = {
  title: "Quorum",
  description: "Defensible, auditable investment theses",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen font-sans">
        <Providers>
          <Nav />
          <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
        </Providers>
      </body>
    </html>
  );
}
