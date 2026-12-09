import Link from "next/link";
import { ArrowRight, FileCheck, GitBranch, Shield, Zap } from "lucide-react";

import { Panel } from "@/components/ui/panel";
import { getHealth } from "@/lib/api";

const pillars = [
  {
    icon: FileCheck,
    title: "Provenance-first",
    body: "Every claim links to a source span — 10-K lines, news sentences, price series.",
  },
  {
    icon: GitBranch,
    title: "Adversarial debate",
    body: "Bull, bear, and risk committee argue it out, so every call carries a documented counter-case and recorded dissent.",
  },
  {
    icon: Shield,
    title: "Audit-ready",
    body: "When your CCO asks why you bought it, hand them the evidence, the debate, and the decision log.",
  },
];

export default async function HomePage() {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  let health: { status: string; db: string; redis: string } | null = null;

  try {
    health = await getHealth();
  } catch {
    health = null;
  }

  const allUp = health?.status === "ok";

  return (
    <div className="space-y-12">
      <section className="animate-in relative overflow-hidden rounded-2xl border border-border/60 bg-surface/80 p-8 shadow-panel md:p-12">
        <div className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-accent/10 blur-3xl" />
        <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-accent">
          Boutique investment research
        </p>
        <h1 className="font-display mt-3 max-w-2xl text-4xl font-medium leading-[1.12] tracking-tight text-foreground md:text-5xl text-balance">
          Defensible theses your IC can actually ship
        </h1>
        <p className="mt-4 max-w-xl text-lg leading-relaxed text-muted-foreground">
          Quorum is an AI research team that shows its evidence, debates itself, remembers every
          call, and proves whether it was right.
        </p>

        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            href="/war-room"
            className="inline-flex items-center gap-2 rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-accent-foreground shadow-glow transition-all hover:bg-accent-hover active:scale-[0.98]"
          >
            Launch War Room
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/journal"
            className="inline-flex items-center gap-2 rounded-lg border border-border/80 bg-surface-raised px-5 py-2.5 text-sm font-medium text-foreground transition-all hover:bg-border/30 active:scale-[0.98]"
          >
            Decision Journal
          </Link>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3 animate-in animate-in-delay-1">
        {pillars.map(({ icon: Icon, title, body }) => (
          <Panel key={title} className="group transition-colors hover:border-accent/20">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-surface-raised ring-1 ring-border/80">
              <Icon className="h-5 w-5 text-accent" />
            </div>
            <h2 className="font-display text-lg font-medium text-foreground">{title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>
          </Panel>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-[1fr_280px] animate-in animate-in-delay-2">
        <Panel padding={false}>
          <div className="border-b border-border/60 px-5 py-4">
            <h2 className="font-display text-lg font-medium">How it works</h2>
            <p className="text-sm text-muted-foreground">From ticker to auditable thesis in minutes</p>
          </div>
          <ol className="divide-y divide-border/60">
            {[
              "Ingest market data, filings, and news with source spans",
              "Four analysts emit typed claims with evidence refs",
              "Bull/bear debate and risk committee calibrate conviction",
              "Portfolio manager decision feeds the flywheel journal",
            ].map((step, i) => (
              <li key={step} className="flex gap-4 px-5 py-4">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent/15 font-mono text-xs font-medium text-accent">
                  {i + 1}
                </span>
                <p className="pt-0.5 text-sm leading-relaxed text-foreground">{step}</p>
              </li>
            ))}
          </ol>
        </Panel>

        <Panel data-testid="api-health-panel">
          <div className="flex items-center gap-2">
            <Zap className="h-4 w-4 text-accent" />
            <h2 className="text-sm font-medium">Platform status</h2>
          </div>
          {health ? (
            <ul className="mt-4 space-y-2">
              {[
                { label: "API", value: health.status, ok: health.status === "ok" },
                { label: "Database", value: health.db, ok: health.db === "up" },
                { label: "Redis", value: health.redis, ok: health.redis === "up" },
              ].map(({ label, value, ok }) => (
                <li key={label} className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">{label}</span>
                  <span
                    className={
                      ok
                        ? "font-mono text-xs uppercase tracking-wide text-success"
                        : "font-mono text-xs uppercase tracking-wide text-destructive"
                    }
                  >
                    {value}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-4 text-sm text-destructive">
              API unreachable. Set <code className="font-mono text-xs">NEXT_PUBLIC_API_URL</code>.
            </p>
          )}
          <a
            href={`${apiUrl}/api/docs`}
            className="mt-4 inline-flex items-center gap-1 text-sm text-accent hover:underline"
          >
            OpenAPI docs
            <ArrowRight className="h-3.5 w-3.5" />
          </a>
          {allUp && (
            <p className="mt-4 rounded-lg bg-success/10 px-3 py-2 text-xs text-success">
              All systems operational
            </p>
          )}
        </Panel>
      </section>
    </div>
  );
}
