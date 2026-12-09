"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Database, Loader2, Plug, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { getAuthMe } from "@/lib/api";
import {
  CONNECTION_ERROR_LABELS,
  connectDataVendor,
  disconnectDataVendor,
  listDataConnections,
  listDataVendors,
  testDataConnection,
  type DataConnection,
  type DataVendor,
} from "@/lib/data-connections";

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

function StatusBadge({ connection }: { connection: DataConnection }) {
  const ok = connection.status === "connected";
  return (
    <span
      data-testid={`data-source-status-${connection.vendor}`}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${
        ok ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive"
      }`}
    >
      {ok ? <CheckCircle2 className="h-3 w-3" /> : <TriangleAlert className="h-3 w-3" />}
      {ok ? "Connected" : connection.status.replaceAll("_", " ")}
    </span>
  );
}

function ConnectedDetails({
  vendor,
  connection,
}: {
  vendor: DataVendor;
  connection: DataConnection;
}) {
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["data-connections"] });

  const testMutation = useMutation({
    mutationFn: () => testDataConnection(vendor.vendor),
    onSuccess: (result) => {
      setNotice({
        ok: result.ok,
        text: result.ok
          ? "Connection verified."
          : (CONNECTION_ERROR_LABELS[result.error ?? ""] ?? "Connection test failed."),
      });
      void refresh();
    },
    onError: (err) => setNotice({ ok: false, text: errorMessage(err, "Test failed") }),
  });

  const disconnectMutation = useMutation({
    mutationFn: () => disconnectDataVendor(vendor.vendor),
    onSuccess: () => {
      setConfirmDisconnect(false);
      void refresh();
    },
    onError: (err) => setNotice({ ok: false, text: errorMessage(err, "Disconnect failed") }),
  });

  return (
    <div className="mt-4 space-y-3">
      <dl className="space-y-2 rounded-lg border border-border/60 bg-background/50 px-4 py-3 text-sm">
        {vendor.fields.map((field) => (
          <div key={field.name} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">{field.label}</dt>
            <dd className="font-mono text-xs text-foreground">
              {connection.hints[field.name] ?? "••••"}
            </dd>
          </div>
        ))}
        <div className="flex justify-between gap-4">
          <dt className="text-muted-foreground">Last successful sync</dt>
          <dd className="text-xs text-foreground">
            {connection.last_success_at
              ? new Date(connection.last_success_at).toLocaleString()
              : "Never"}
          </dd>
        </div>
        {connection.last_error && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted-foreground">Last error</dt>
            <dd className="max-w-[320px] text-right text-xs text-destructive">
              {CONNECTION_ERROR_LABELS[connection.last_error] ?? connection.last_error}
            </dd>
          </div>
        )}
      </dl>

      {notice && (
        <p className={`text-xs ${notice.ok ? "text-success" : "text-destructive"}`}>
          {notice.text}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          disabled={testMutation.isPending}
          onClick={() => {
            setNotice(null);
            testMutation.mutate();
          }}
        >
          {testMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Test connection"}
        </Button>
        {confirmDisconnect ? (
          <>
            <Button
              className="bg-destructive text-destructive-foreground hover:opacity-90"
              disabled={disconnectMutation.isPending}
              onClick={() => disconnectMutation.mutate()}
            >
              {disconnectMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                "Confirm disconnect"
              )}
            </Button>
            <Button variant="ghost" onClick={() => setConfirmDisconnect(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <Button
            variant="ghost"
            className="text-destructive hover:bg-destructive/10 hover:text-destructive"
            onClick={() => setConfirmDisconnect(true)}
          >
            Disconnect
          </Button>
        )}
      </div>
    </div>
  );
}

function ConnectForm({ vendor }: { vendor: DataVendor }) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>({});

  const connectMutation = useMutation({
    mutationFn: () => connectDataVendor(vendor.vendor, values),
    onSuccess: () => {
      // Drop the secret from component state as soon as it has been sent.
      setValues({});
      void queryClient.invalidateQueries({ queryKey: ["data-connections"] });
    },
  });

  const complete = vendor.fields.every((f) => (values[f.name] ?? "").trim().length > 0);

  return (
    <form
      className="mt-4 space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (complete) connectMutation.mutate();
      }}
    >
      {vendor.fields.map((field) => (
        <label key={field.name} className="block text-sm">
          <span className="text-muted-foreground">{field.label}</span>
          <input
            type={field.secret ? "password" : "text"}
            autoComplete="off"
            spellCheck={false}
            value={values[field.name] ?? ""}
            onChange={(e) => setValues((prev) => ({ ...prev, [field.name]: e.target.value }))}
            data-testid={`data-source-input-${vendor.vendor}-${field.name}`}
            className="mt-1 w-full rounded-lg border border-border/60 bg-background px-3 py-2 font-mono text-sm outline-none ring-accent focus:ring-1"
          />
        </label>
      ))}
      <p className="text-xs text-muted-foreground">
        Credentials are encrypted at rest and never shown again. Only a masked hint is kept for
        display.
      </p>
      {connectMutation.isError && (
        <p className="text-xs text-destructive">
          {errorMessage(connectMutation.error, "Could not connect")}
        </p>
      )}
      <Button type="submit" disabled={!complete || connectMutation.isPending}>
        {connectMutation.isPending ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <>
            <Plug className="h-4 w-4" />
            Verify and connect
          </>
        )}
      </Button>
    </form>
  );
}

function VendorCard({
  vendor,
  connection,
}: {
  vendor: DataVendor;
  connection: DataConnection | undefined;
}) {
  return (
    <Panel data-testid={`data-source-card-${vendor.vendor}`}>
      <div className="flex items-start gap-4">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
          <Database className="h-5 w-5 text-accent" />
        </div>
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-base font-medium text-foreground">
              {vendor.display_name}
            </h2>
            {vendor.demo && (
              <span className="rounded-full bg-warning/10 px-2 py-0.5 text-xs font-medium text-warning">
                Demo - synthetic data
              </span>
            )}
            {!vendor.available && (
              <span className="rounded-full bg-border/40 px-2 py-0.5 text-xs font-medium text-muted-foreground">
                Coming soon
              </span>
            )}
            {connection && <StatusBadge connection={connection} />}
          </div>
          <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
            {vendor.description}
          </p>
          {vendor.available &&
            (connection ? (
              <ConnectedDetails vendor={vendor} connection={connection} />
            ) : (
              <ConnectForm vendor={vendor} />
            ))}
        </div>
      </div>
    </Panel>
  );
}

export default function DataSourcesPage() {
  const meQuery = useQuery({ queryKey: ["auth", "me"], queryFn: getAuthMe, retry: false });
  const isAdmin = meQuery.data?.role === "admin";

  const vendorsQuery = useQuery({
    queryKey: ["data-connections", "vendors"],
    queryFn: listDataVendors,
    enabled: isAdmin,
    retry: false,
  });
  const connectionsQuery = useQuery({
    queryKey: ["data-connections"],
    queryFn: listDataConnections,
    enabled: isAdmin,
    retry: false,
  });

  const byVendor = new Map((connectionsQuery.data ?? []).map((c) => [c.vendor, c]));

  return (
    <div>
      <PageHeader
        eyebrow="Workspace"
        title="Data sources"
        description="Connect your own data subscriptions. Licensed content stays private to your organization."
      />
      <div className="space-y-4 animate-in animate-in-delay-1">
        <Link
          href="/settings"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to settings
        </Link>

        {meQuery.isLoading ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading…
          </p>
        ) : !isAdmin ? (
          <Panel>
            <p className="text-sm text-muted-foreground" data-testid="data-sources-admin-only">
              Admin role required to manage data connections.
            </p>
          </Panel>
        ) : vendorsQuery.isLoading || connectionsQuery.isLoading ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading data sources…
          </p>
        ) : vendorsQuery.isError || connectionsQuery.isError ? (
          <p className="text-sm text-destructive">
            {errorMessage(vendorsQuery.error ?? connectionsQuery.error, "Could not load data sources.")}
          </p>
        ) : (
          (vendorsQuery.data ?? []).map((vendor) => (
            <VendorCard key={vendor.vendor} vendor={vendor} connection={byVendor.get(vendor.vendor)} />
          ))
        )}

        <p className="text-xs text-muted-foreground">
          Confirm your vendor agreement allows use with third-party AI tools before connecting.
          Not investment advice.
        </p>
      </div>
    </div>
  );
}
