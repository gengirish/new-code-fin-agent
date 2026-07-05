"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiRequestError, createAnalysisRun } from "@/lib/api";

export function CreateRunForm() {
  const router = useRouter();
  const [ticker, setTicker] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (symbol: string) => createAnalysisRun(symbol),
    onSuccess: (data) => {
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
    <form
      onSubmit={handleSubmit}
      className="rounded-lg border border-border bg-surface p-6"
    >
      <h2 className="text-lg font-medium">Start analysis</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Enter a ticker to launch the multi-agent research workflow.
      </p>

      <div className="mt-4 flex flex-col gap-3 sm:flex-row">
        <input
          type="text"
          value={ticker}
          onChange={(e) => setTicker(e.target.value.toUpperCase())}
          placeholder="AAPL"
          maxLength={32}
          className="flex-1 rounded-md border border-border bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-2"
          disabled={mutation.isPending}
        />
        <button
          type="submit"
          disabled={mutation.isPending}
          className="inline-flex items-center justify-center gap-2 rounded-md bg-accent px-4 py-2 text-sm font-medium text-background transition-opacity hover:opacity-90 disabled:opacity-50"
        >
          {mutation.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
          Run analysis
        </button>
      </div>

      {error && <p className="mt-3 text-sm text-destructive">{error}</p>}

      <p className="mt-4 text-xs text-muted-foreground">
        Requires{" "}
        <code className="rounded bg-border px-1 py-0.5">NEXT_PUBLIC_DEV_AUTH_TOKEN</code> with
        analyst role until Clerk auth ships.
      </p>
    </form>
  );
}
