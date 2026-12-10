import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Check, X } from "lucide-react";

import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { CHATGPT_COMPARISON } from "@/content/compare-chatgpt";

const OTHER = CHATGPT_COMPARISON?.chatgpt.product ?? "ChatGPT";

export const metadata: Metadata = {
  title: `Quorum vs ${OTHER} for IC memos`,
  description: `The same ticker run through Quorum and ${OTHER}: span citations, recorded dissent, and a journal entry next to a single model answer.`,
};

const rows = [
  { label: "Each claim cites the exact source span", quorum: true, chat: false },
  { label: "Bear case and dissent recorded with the call", quorum: true, chat: false },
  { label: "Decision logged with a timestamp and scored against outcomes", quorum: true, chat: false },
  { label: "Runs logged per firm with an exportable, hashed record", quorum: true, chat: false },
];

export default function CompareChatGptPage() {
  const c = CHATGPT_COMPARISON;
  // Only a real, live-mode capture is ever published.
  if (!c || c.quorum.mode !== "live") notFound();

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Comparison"
        title={`Quorum vs ${c.chatgpt.product} for IC memos`}
        description={`${c.ticker}, run both ways on ${c.capturedOn}. Same day, same ticker, unedited output.`}
      />

      <Panel padding={false}>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border/60 text-left text-muted-foreground">
              <th className="px-5 py-3 font-medium">What your CCO and IC ask for</th>
              <th className="px-5 py-3 font-medium">Quorum</th>
              <th className="px-5 py-3 font-medium">{c.chatgpt.product}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border/60">
            {rows.map((r) => (
              <tr key={r.label}>
                <td className="px-5 py-3 text-foreground">{r.label}</td>
                <td className="px-5 py-3">
                  {r.quorum ? <Check className="h-4 w-4 text-success" aria-label="Yes" /> : null}
                </td>
                <td className="px-5 py-3">
                  {r.chat ? null : <X className="h-4 w-4 text-muted-foreground" aria-label="No" />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <section className="grid gap-4 lg:grid-cols-2">
        <Panel>
          <h2 className="font-display text-lg font-medium">Quorum</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {c.quorum.rating} · conviction {Math.round(c.quorum.conviction * 100)}%
          </p>

          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-accent">
            Claims with evidence
          </h3>
          <ul className="mt-2 space-y-3">
            {c.quorum.claims.map((claim) => (
              <li key={claim.text} className="rounded-lg border border-border/60 p-3 text-sm">
                <p className="text-foreground">{claim.text}</p>
                <blockquote className="mt-2 border-l-2 border-accent/40 pl-3 text-xs text-muted-foreground">
                  “{claim.evidenceSpan}”
                </blockquote>
                <a
                  href={claim.sourceUrl}
                  className="mt-1 inline-block text-xs text-accent hover:underline"
                  rel="noopener noreferrer"
                  target="_blank"
                >
                  {claim.sourceLabel}
                </a>
                <span className="ml-2 text-xs text-muted-foreground">
                  {claim.agent} · {claim.stance}
                </span>
              </li>
            ))}
          </ul>

          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-accent">
            Debate excerpt
          </h3>
          <p className="mt-2 text-sm"><span className="font-medium">Bull:</span> {c.quorum.debate.bull}</p>
          <p className="mt-2 text-sm"><span className="font-medium">Bear:</span> {c.quorum.debate.bear}</p>

          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-accent">
            Recorded dissent
          </h3>
          <p className="mt-2 whitespace-pre-line text-sm">{c.quorum.dissent}</p>

          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-accent">
            Journal entry
          </h3>
          <p className="mt-2 text-sm">{c.quorum.journalEntry}</p>
        </Panel>

        <Panel>
          <h2 className="font-display text-lg font-medium">{c.chatgpt.product}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{c.chatgpt.model}</p>
          <p className="mt-1 text-xs text-muted-foreground">{c.chatgpt.via}</p>
          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Prompt
          </h3>
          <p className="mt-2 text-sm italic">{c.chatgpt.prompt}</p>
          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Answer (unedited)
          </h3>
          <p className="mt-2 whitespace-pre-wrap text-sm">{c.chatgpt.answer}</p>
        </Panel>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-4">
        <Link
          href="/war-room"
          className="inline-flex items-center rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-accent-foreground"
        >
          Run your own ticker
        </Link>
        <p className="text-xs text-muted-foreground">
          Not investment advice. Quorum is research tooling; output is for human review before IC
          or client use.
        </p>
      </div>
    </div>
  );
}
