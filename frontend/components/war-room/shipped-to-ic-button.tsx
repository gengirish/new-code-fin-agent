"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, Send } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { trackThesisShippedToIc } from "@/lib/analytics";
import { shipDecisionToIc } from "@/lib/api";
import { cn } from "@/lib/utils";

interface ShippedToIcButtonProps {
  runId: string;
  decisionId?: string | null;
  ticker: string;
  action: string;
  conviction: number | null;
  shippedTo?: "ic" | "client" | "internal" | null;
  className?: string;
}

export function ShippedToIcButton({
  runId,
  decisionId,
  ticker,
  action,
  conviction,
  shippedTo,
  className,
}: ShippedToIcButtonProps) {
  const queryClient = useQueryClient();
  const [destination, setDestination] = useState<"ic" | "client" | "internal">(
    shippedTo ?? "ic",
  );

  const shipMutation = useMutation({
    mutationFn: () => {
      if (!decisionId) {
        throw new Error("Decision not available yet");
      }
      return shipDecisionToIc(decisionId, destination);
    },
    onSuccess: () => {
      trackThesisShippedToIc({
        run_id: runId,
        ticker,
        action,
        conviction,
        destination,
      });
      void queryClient.invalidateQueries({ queryKey: ["journal-decisions"] });
    },
  });

  const shipped = shippedTo != null;
  const disabled = !decisionId || shipMutation.isPending;

  if (shipped) {
    return (
      <div
        className={cn(
          "inline-flex items-center gap-2 rounded-lg border border-success/30 bg-success/10 px-4 py-2 text-sm text-success",
          className,
        )}
        data-testid="shipped-to-ic-done"
      >
        <CheckCircle2 className="h-4 w-4" />
        Marked shipped to {shippedTo === "ic" ? "IC" : shippedTo}
      </div>
    );
  }

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      <select
        value={destination}
        onChange={(e) =>
          setDestination(e.target.value as "ic" | "client" | "internal")
        }
        disabled={disabled}
        className="rounded-lg border border-border/80 bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-accent/40 focus:ring-2 focus:ring-accent/25 disabled:opacity-50"
        aria-label="Ship destination"
      >
        <option value="ic">Investment committee</option>
        <option value="client">Client memo</option>
        <option value="internal">Internal research</option>
      </select>
      <Button
        type="button"
        data-testid="shipped-to-ic-button"
        onClick={() => shipMutation.mutate()}
        disabled={disabled}
        className="gap-2"
      >
        {shipMutation.isPending ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" />
            Saving…
          </>
        ) : (
          <>
            <Send className="h-4 w-4" />
            Mark shipped
          </>
        )}
      </Button>
      {!decisionId && (
        <p className="text-xs text-muted-foreground">Waiting for journal decision…</p>
      )}
      {shipMutation.isError && (
        <p className="w-full text-xs text-destructive">
          {shipMutation.error instanceof Error
            ? shipMutation.error.message
            : "Failed to mark shipped"}
        </p>
      )}
    </div>
  );
}
