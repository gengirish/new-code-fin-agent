"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2, Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Panel, PanelHeader } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import { trackAnalysisRunStarted } from "@/lib/analytics";
import { ApiRequestError, createAnalysisRun } from "@/lib/api";
import {
  TICKER_MAX_LENGTH,
  TICKER_PATTERN,
  checkTicker,
  normalizeTickerInput,
} from "@/lib/ticker";

export function CreateRunForm() {
  const router = useRouter();
  const [ticker, setTicker] = useState("");
  const [error, setError] = useState<string | null>(null);
  const check = checkTicker(ticker);
  // Show the validation hint only once something has been typed.
  const hint = ticker && !check.ok ? check.message : null;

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
    if (!check.ok) {
      setError(check.message);
      return;
    }
    mutation.mutate(check.ticker);
  }

  return (
    <form onSubmit={handleSubmit} className="animate-in">
      <Panel>
        <PanelHeader
        title="Start analysis"
        description="Enter a ticker to launch the full multi-agent research workflow."
      />

      <label
        htmlFor="war-room-ticker"
        className="mb-2 block text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground"
      >
        Ticker symbol
      </label>
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 font-mono text-xs text-muted">
            $
          </span>
          <input
            id="war-room-ticker"
            name="ticker"
            type="text"
            data-testid="war-room-ticker-input"
            value={ticker}
            onChange={(e) => {
              setTicker(normalizeTickerInput(e.target.value));
              setError(null);
            }}
            placeholder="AAPL"
            required
            pattern={TICKER_PATTERN}
            maxLength={TICKER_MAX_LENGTH}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            aria-invalid={hint ? true : undefined}
            aria-describedby="war-room-ticker-help"
            className="w-full rounded-lg border border-border/80 bg-background py-3 pl-8 pr-4 font-mono text-lg tracking-wide text-foreground outline-none ring-accent/0 transition-shadow placeholder:text-muted focus:border-accent/40 focus:ring-2 focus:ring-accent/25"
            disabled={mutation.isPending}
          />
        </div>
        <button
          type="submit"
          data-testid="war-room-submit"
          disabled={mutation.isPending || !check.ok}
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

      <p
        id="war-room-ticker-help"
        data-testid="war-room-ticker-help"
        className={cn("mt-2 text-xs", hint || error ? "text-destructive" : "text-muted-foreground")}
        role={hint || error ? "alert" : undefined}
      >
        {error ?? hint ?? "Letters, digits, '.', '-' or '&' — e.g. MSFT, BRK.B, TATASTEEL.NS"}
      </p>

      <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
        Sign in and select your organization in the sidebar. API calls use your Clerk session token.
      </p>
      </Panel>
    </form>
  );
}
