import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Offline",
  robots: { index: false, follow: false },
};

export default function OfflinePage() {
  return (
    <div className="mx-auto flex min-h-[60vh] max-w-lg flex-col items-center justify-center gap-6 px-6 text-center">
      <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-accent/15 text-2xl font-semibold text-accent">
        Q
      </div>
      <div className="space-y-2">
        <h1 className="font-display text-3xl font-medium tracking-tight">You&apos;re offline</h1>
        <p className="text-muted-foreground">
          Quorum needs a network connection for live research runs, evidence, and journal sync.
          Cached pages may still be available once you reconnect.
        </p>
      </div>
      <Link
        href="/"
        className="inline-flex items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-accent-foreground transition hover:bg-accent/90"
      >
        Try again
      </Link>
      <p className="text-xs text-muted-foreground" data-testid="compliance-disclaimer">
        This is research tooling, not investment advice. Past performance does not guarantee future
        results.
      </p>
    </div>
  );
}
