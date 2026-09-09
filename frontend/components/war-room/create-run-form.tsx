"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2, Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Panel, PanelHeader } from "@/components/ui/panel";
import { trackAnalysisRunStarted } from "@/lib/analytics";
import { ApiRequestError, createAnalysisRun } from "@/lib/api";

export function CreateRunForm() {
  const router = useRouter();
  const [ticker, setTicker] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (symbol: string) => createAnalysisRun(symbol),
    onSuccess: (data, symbol) => {
      trackAnalysisRunStarted({ run_id: data.run_id, ticker: symbol });
      router.push(`/war-room/${data.run_id}`);
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        setError(err.message);
      } else {
        setError("Failed to start analysis run");
      }
    },
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const symbol = ticker.trim().toUpperCase();
    if (!symbol) {
      setError("Enter a ticker symbol");
      return;
    }
    mutation.mutate(symbol);
  }

  return (
    <form onSubmit={handleSubmit} className="animate-in">
      <Panel>
        <PanelHeader
        title="Start analysis"
        description="Enter a ticker to launch the full multi-agent research workflow."
      />

      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 font-mono text-xs text-muted">
            $
          </span>
          <input
            type="text"
            data-testid="war-room-ticker-input"
            value={ticker}
            onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="AAPL"
            maxLength={32}
            className="w-full rounded-lg border border-border/80 bg-background py-3 pl-8 pr-4 font-mono text-lg tracking-wide text-foreground outline-none ring-accent/0 transition-shadow placeholder:text-muted focus:border-accent/40 focus:ring-2 focus:ring-accent/25"
            disabled={mutation.isPending}
          />
        </div>
        <button
          type="submit"
          data-testid="war-room-submit"
          disabled={mutation.isPending}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-6 py-3 text-sm font-medium text-accent-foreground shadow-glow transition-all hover:bg-accent-hover active:scale-[0.98] disabled:opacity-50"
        >
          {mutation.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Play className="h-4 w-4 fill-current" />
          )}
          Run analysis
        </button>
      </div>

      {error && <p className="mt-3 text-sm text-destructive">{error}</p>}

      <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
        Sign in and select your organization in the sidebar. API calls use your Clerk session token.
      </p>
      </Panel>
    </form>
  );
}
