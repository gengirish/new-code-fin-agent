import Link from "next/link";

import { getHealth } from "@/lib/api";

export default async function HomePage() {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  let health: { status: string; db: string; redis: string } | null = null;

  try {
    health = await getHealth();
  } catch {
    health = null;
  }

  return (
    <div className="max-w-2xl">
      <p className="text-sm uppercase tracking-widest text-muted-foreground">Quorum</p>
      <h1 className="mt-2 text-4xl font-semibold leading-tight">
        Defensible, auditable investment theses
      </h1>
      <p className="mt-4 leading-relaxed text-muted-foreground">
        AI research team for boutique investment firms — provenance-first claims, adversarial
        debate, and decision memory.
      </p>

      <div className="mt-8 flex flex-wrap gap-3">
        <Link
          href="/war-room"
          className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-background hover:opacity-90"
        >
          Open War Room
        </Link>
        <Link
          href="/journal"
          className="rounded-md border border-border bg-surface px-4 py-2 text-sm font-medium hover:bg-border/60"
        >
          Decision Journal
        </Link>
      </div>

      <section className="mt-10 rounded-xl border border-border bg-surface p-5">
        <h2 className="text-sm font-medium">API health</h2>
        {health ? (
          <ul className="mt-3 space-y-1 text-sm text-muted-foreground">
            <li>Status: {health.status}</li>
            <li>Database: {health.db}</li>
            <li>Redis: {health.redis}</li>
          </ul>
        ) : (
          <p className="mt-3 text-sm text-destructive">
            API unreachable at {apiUrl}. Set <code>NEXT_PUBLIC_API_URL</code>.
          </p>
        )}
        <p className="mt-4 text-sm">
          <a href={`${apiUrl}/api/docs`} className="text-accent hover:underline">
            OpenAPI docs →
          </a>
        </p>
      </section>

      <p className="mt-8 text-xs text-muted">
        Not investment advice. Research tooling only.
      </p>
    </div>
  );
}
