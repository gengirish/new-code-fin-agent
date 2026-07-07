"use client";

import { CheckCircle2, Send } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { trackThesisShippedToIc } from "@/lib/analytics";
import { cn } from "@/lib/utils";

interface ShippedToIcButtonProps {
  runId: string;
  ticker: string;
  action: string;
  conviction: number | null;
  className?: string;
}

const STORAGE_PREFIX = "quorum_shipped_ic_";

export function ShippedToIcButton({
  runId,
  ticker,
  action,
  conviction,
  className,
}: ShippedToIcButtonProps) {
  const [shipped, setShipped] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.localStorage.getItem(`${STORAGE_PREFIX}${runId}`) === "1";
  });
  const [destination, setDestination] = useState<"ic" | "client" | "internal">("ic");

  function handleShip() {
    trackThesisShippedToIc({
      run_id: runId,
      ticker,
      action,
      conviction,
      destination,
    });
    window.localStorage.setItem(`${STORAGE_PREFIX}${runId}`, "1");
    setShipped(true);
  }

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
        Marked shipped to {destination === "ic" ? "IC" : destination}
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
        className="rounded-lg border border-border/80 bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-accent/40 focus:ring-2 focus:ring-accent/25"
        aria-label="Ship destination"
      >
        <option value="ic">Investment committee</option>
        <option value="client">Client memo</option>
        <option value="internal">Internal research</option>
      </select>
      <Button
        type="button"
        data-testid="shipped-to-ic-button"
        onClick={handleShip}
        className="gap-2"
      >
        <Send className="h-4 w-4" />
        Mark shipped
      </Button>
    </div>
  );
}
