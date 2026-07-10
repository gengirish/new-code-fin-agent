"use client";

import { useAuthReady } from "@/lib/auth-ready-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, Check, ExternalLink, Loader2 } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { acknowledgeAlert, listAlerts } from "@/lib/api";
import type { Alert } from "@/lib/types";
import { cn } from "@/lib/utils";

function AlertRow({
  alert,
  canAcknowledge,
  onAcknowledge,
  isAcknowledging,
}: {
  alert: Alert;
  canAcknowledge: boolean;
  onAcknowledge: (id: string) => void;
  isAcknowledging: boolean;
}) {
  const acknowledged = Boolean(alert.acknowledged_at);

  return (
    <li
      className={cn(
        "flex flex-wrap items-start justify-between gap-4 px-5 py-4 transition-colors",
        !acknowledged && "bg-accent/5",
      )}
    >
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={cn(
              "inline-flex rounded-full px-2.5 py-0.5 text-[10px] font-medium uppercase tracking-wide ring-1",
              alert.alert_type === "thesis_changed"
                ? "bg-accent/10 text-accent ring-accent/25"
                : "bg-surface-raised text-muted-foreground ring-border/60",
            )}
          >
            {alert.alert_type.replace(/_/g, " ")}
          </span>
          {acknowledged && (
            <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
              Acknowledged
            </span>
          )}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-foreground">{alert.message}</p>
        <p className="mt-2 text-xs text-muted-foreground">
          {new Date(alert.created_at).toLocaleString()}
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <Link href={`/war-room/${alert.analysis_run_id}`}>
          <Button variant="ghost" className="px-3 py-2">
            <ExternalLink className="h-4 w-4" />
            Run
          </Button>
        </Link>
        {canAcknowledge && !acknowledged && (
          <Button
            variant="secondary"
            disabled={isAcknowledging}
            onClick={() => onAcknowledge(alert.id)}
          >
            {isAcknowledging ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <>
                <Check className="h-4 w-4" />
                Acknowledge
              </>
            )}
          </Button>
        )}
      </div>
    </li>
  );
}

export default function AlertsPage() {
  const queryClient = useQueryClient();
  const { isLoaded, isSignedIn } = useAuthReady();

  const alertsQuery = useQuery({
    queryKey: ["alerts"],
    queryFn: listAlerts,
    enabled: isLoaded && isSignedIn,
  });

  const ackMutation = useMutation({
    mutationFn: acknowledgeAlert,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["alerts"] });
    },
  });

  const result = alertsQuery.data;
  const alerts = result?.items ?? [];
  const endpointAvailable = result?.endpointAvailable ?? true;
  const unacknowledged = alerts.filter((a) => !a.acknowledged_at).length;

  return (
    <div>
      <PageHeader
        eyebrow="Watchlist autopilot"
        title="Alerts"
        description="Thesis-change notifications when conviction or stance shifts on re-run."
      />

      <Panel padding={false} className="animate-in animate-in-delay-1 overflow-hidden" data-testid="alerts-panel">
        <div className="flex items-center justify-between border-b border-border/60 px-5 py-4">
          <div>
            <h2 className="font-display text-lg font-medium">Thesis changes</h2>
            <p className="text-sm text-muted-foreground">
              {alertsQuery.isLoading
                ? "Loading…"
                : `${alerts.length} alert${alerts.length === 1 ? "" : "s"}${unacknowledged > 0 ? ` · ${unacknowledged} unread` : ""}`}
            </p>
          </div>
          <Bell className="h-5 w-5 text-muted" />
        </div>

        {alertsQuery.isLoading ? (
          <div className="flex items-center justify-center px-5 py-16 text-sm text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            Loading alerts…
          </div>
        ) : alerts.length === 0 ? (
          <div className="flex flex-col items-center px-5 py-16 text-center" data-testid="alerts-empty">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-surface-raised ring-1 ring-border/60">
              <BellOff className="h-5 w-5 text-muted-foreground" />
            </div>
            <p className="mt-4 text-sm font-medium text-foreground">No alerts yet</p>
            <p className="mt-1 max-w-sm text-sm text-muted-foreground">
              {endpointAvailable
                ? "Add tickers to a watchlist — autopilot re-runs will surface thesis shifts here."
                : "Alerts API is not deployed yet. Watchlist autopilot will populate this feed when the endpoint ships."}
            </p>
            <Link href="/watchlists" className="mt-4">
              <Button variant="secondary">Manage watchlists</Button>
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-border/40">
            {alerts.map((alert) => (
              <AlertRow
                key={alert.id}
                alert={alert}
                canAcknowledge={endpointAvailable}
                isAcknowledging={ackMutation.isPending && ackMutation.variables === alert.id}
                onAcknowledge={(id) => ackMutation.mutate(id)}
              />
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
