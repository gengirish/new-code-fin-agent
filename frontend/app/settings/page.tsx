"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Building2,
  CreditCard,
  Database,
  Download,
  Key,
  Loader2,
  Mail,
  Palette,
  Shield,
  Trash2,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ThemePreferenceControl } from "@/components/theme-toggle";
import { Button, ButtonLink } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { StatCard } from "@/components/ui/stat-card";
import {
  ApiRequestError,
  createBillingCheckout,
  exportOrgData,
  getAuditLog,
  getAuthMe,
  getBillingUsage,
  requestDataDeletion,
  syncAuthOrg,
} from "@/lib/api";
import {
  BILLING_CONTACT_EMAIL,
  isBillingStubResponse,
  isBillingStubUsage,
} from "@/lib/billing";

function SettingsContent() {
  const searchParams = useSearchParams();
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [deleteReason, setDeleteReason] = useState("");
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const [checkoutSuccessNotice, setCheckoutSuccessNotice] = useState<string | null>(null);
  const [checkoutStub, setCheckoutStub] = useState(false);

  useEffect(() => {
    if (searchParams.get("checkout") === "success") {
      setCheckoutSuccessNotice("Checkout complete — your plan will update shortly.");
    }
  }, [searchParams]);

  const {
    data: me,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: getAuthMe,
    retry: (failureCount, err) => {
      if (err instanceof ApiRequestError && err.status === 403) {
        return failureCount < 1;
      }
      return failureCount < 2;
    },
  });

  const isAdmin = me?.role === "admin";

  const billingQuery = useQuery({
    queryKey: ["billing", "usage"],
    queryFn: getBillingUsage,
    // Start alongside /auth/me rather than after it (QA D8). Both are admin-only:
    // a viewer gets a 403 that is never rendered (those panels need isAdmin).
    enabled: me ? isAdmin : true,
    retry: false,
  });

  const auditLogQuery = useQuery({
    queryKey: ["admin", "audit-log"],
    queryFn: () => getAuditLog({ limit: 25 }),
    // Start alongside /auth/me rather than after it (QA D8). Both are admin-only:
    // a viewer gets a 403 that is never rendered (those panels need isAdmin).
    enabled: me ? isAdmin : true,
    retry: false,
  });

  const billingUnavailable =
    checkoutStub || isBillingStubUsage(billingQuery.data);

  useEffect(() => {
    if (!error || !(error instanceof ApiRequestError && error.status === 403)) return;
    void syncAuthOrg({}).then(() => refetch());
  }, [error, refetch]);

  const checkoutMutation = useMutation({
    mutationFn: () => createBillingCheckout("pro"),
    onSuccess: (data) => {
      if (isBillingStubResponse(data)) {
        setCheckoutStub(true);
        return;
      }
      if (data.url) window.location.href = data.url;
    },
  });

  const exportMutation = useMutation({
    mutationFn: exportOrgData,
    onSuccess: (data) => {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `quorum-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setExportStatus("Export downloaded.");
    },
    onError: () => setExportStatus(null),
  });

  const deletionMutation = useMutation({
    mutationFn: () => requestDataDeletion(deleteReason.trim() || undefined),
    onSuccess: (data) => {
      setShowDeleteConfirm(false);
      setDeleteReason("");
      setExportStatus(data.message);
    },
  });

  const orgLabel = me?.org_name ?? "Not synced";
  const roleLabel = me?.role ?? "—";
  const emailLabel = me?.email ?? "—";
  const clerkOrgId = me?.clerk_org_id ?? "—";
  const usage = billingQuery.data;

  return (
    <div>
      <PageHeader
        eyebrow="Workspace"
        title="Settings"
        description="Appearance, organization, billing, compliance, and API keys."
      />

      <div className="space-y-4 animate-in animate-in-delay-1">
        {checkoutSuccessNotice && (
          <Panel className="border-success/30 bg-success/5">
            <p className="text-sm text-success">{checkoutSuccessNotice}</p>
          </Panel>
        )}

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <Palette className="h-5 w-5 text-accent" />
            </div>
            <div className="flex-1">
              <h2 className="font-display text-base font-medium text-foreground">Appearance</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                Color theme for this browser. Stored locally, not synced across devices.
              </p>
              <div className="mt-4">
                <ThemePreferenceControl />
              </div>
            </div>
          </div>
        </Panel>

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <Building2 className="h-5 w-5 text-accent" />
            </div>
            <div className="flex-1">
              <h2 className="font-display text-base font-medium text-foreground">Organization</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                Active workspace from Clerk, synced to Quorum via{" "}
                <code className="text-xs">/api/v1/auth/me</code>.
              </p>
              {isLoading ? (
                <p className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading org context…
                </p>
              ) : (
                <dl className="mt-4 space-y-2 rounded-lg border border-border/60 bg-background/50 px-4 py-3 text-sm" data-testid="settings-org-panel">
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">Organization</dt>
                    <dd className="font-medium text-foreground">{orgLabel}</dd>
                  </div>
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">Role</dt>
                    <dd className="font-mono text-xs text-foreground">{roleLabel}</dd>
                  </div>
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">Clerk org ID</dt>
                    <dd className="max-w-[220px] truncate font-mono text-xs text-muted-foreground">
                      {clerkOrgId}
                    </dd>
                  </div>
                </dl>
              )}
              {error && !(error instanceof ApiRequestError && error.status === 403) && (
                <p className="mt-3 text-xs text-destructive">
                  Could not load org context — sign in and select an organization.
                </p>
              )}
            </div>
          </div>
        </Panel>

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <CreditCard className="h-5 w-5 text-accent" />
            </div>
            <div className="flex-1">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <h2 className="font-display text-base font-medium text-foreground">Billing</h2>
                  <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                    Usage summary and plan upgrades — admin only.
                  </p>
                </div>
                <ButtonLink href="/pricing" variant="ghost" className="text-accent">
                  View pricing
                </ButtonLink>
              </div>

              {!isAdmin ? (
                <p className="mt-4 rounded-lg border border-dashed border-border/60 bg-background/50 px-4 py-3 text-sm text-muted-foreground">
                  Admin role required to view usage and manage billing.
                </p>
              ) : billingQuery.isLoading ? (
                <p className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading usage…
                </p>
              ) : billingQuery.isError ? (
                <p className="mt-4 text-sm text-destructive">
                  {billingQuery.error instanceof Error
                    ? billingQuery.error.message
                    : "Could not load billing usage."}
                </p>
              ) : (
                <>
                  <div className="mt-4 grid gap-3 sm:grid-cols-3">
                    {/* Usage is metered when a run completes, so this counts completed
                        runs only; War Room counts every run row (QA D12). */}
                    <StatCard
                      label="Completed runs (billed)"
                      value={String(usage?.total_analysis_runs ?? 0)}
                      hint="All time · failed and in-review runs are not billed"
                    />
                    <StatCard
                      label="Plan"
                      value={usage?.subscription?.plan ?? "Free"}
                      hint={usage?.subscription?.status ?? "No active subscription"}
                    />
                    <StatCard
                      label="Usage records"
                      value={String(usage?.records.length ?? 0)}
                      hint="Recent metered events"
                    />
                  </div>
                  <div className="mt-4 flex flex-wrap gap-3">
                    {billingUnavailable ? (
                      <a
                        href={`mailto:${BILLING_CONTACT_EMAIL}?subject=Pro%20plan%20inquiry`}
                        data-testid="settings-contact-billing"
                      >
                        <Button variant="secondary">
                          <Mail className="h-4 w-4" />
                          Contact us
                        </Button>
                      </a>
                    ) : (
                      <Button
                        disabled={checkoutMutation.isPending}
                        onClick={() => checkoutMutation.mutate()}
                      >
                        {checkoutMutation.isPending ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          "Upgrade to Pro"
                        )}
                      </Button>
                    )}
                    {billingUnavailable && (
                      <p className="w-full text-xs text-muted-foreground">
                        Self-serve checkout is unavailable in this environment — email us to upgrade.
                      </p>
                    )}
                    {checkoutMutation.isError && (
                      <p className="w-full text-xs text-destructive">
                        {checkoutMutation.error instanceof Error
                          ? checkoutMutation.error.message
                          : "Checkout failed"}
                      </p>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </Panel>

        {isAdmin && (
          <Panel data-testid="settings-audit-trail">
            <div className="flex items-start gap-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
                <Shield className="h-5 w-5 text-accent" />
              </div>
              <div className="flex-1">
                <h2 className="font-display text-base font-medium text-foreground">Audit trail</h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                  Immutable log of compliance-sensitive actions — exports, decisions, reports, and
                  API keys.
                </p>

                {auditLogQuery.isLoading ? (
                  <p className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Loading audit log…
                  </p>
                ) : auditLogQuery.isError ? (
                  <p className="mt-4 text-sm text-destructive">
                    {auditLogQuery.error instanceof Error
                      ? auditLogQuery.error.message
                      : "Could not load audit log."}
                  </p>
                ) : (auditLogQuery.data?.length ?? 0) === 0 ? (
                  <p className="mt-4 rounded-lg border border-dashed border-border/60 bg-background/50 px-4 py-3 text-sm text-muted-foreground">
                    No audit events yet.
                  </p>
                ) : (
                  <div className="mt-4 overflow-x-auto rounded-lg border border-border/60">
                    <table className="w-full min-w-[640px] text-left text-sm">
                      <thead className="border-b border-border/60 bg-background/50 text-xs uppercase tracking-wide text-muted-foreground">
                        <tr>
                          <th className="px-4 py-2 font-medium">Time</th>
                          <th className="px-4 py-2 font-medium">Action</th>
                          <th className="px-4 py-2 font-medium">Resource</th>
                          <th className="px-4 py-2 font-medium">Details</th>
                        </tr>
                      </thead>
                      <tbody>
                        {auditLogQuery.data?.map((entry) => (
                          <tr
                            key={entry.id}
                            className="border-b border-border/40 last:border-0"
                          >
                            <td className="whitespace-nowrap px-4 py-2 font-mono text-xs text-muted-foreground">
                              {new Date(entry.created_at).toLocaleString()}
                            </td>
                            <td className="px-4 py-2 font-medium text-foreground">
                              {entry.action.replaceAll("_", " ")}
                            </td>
                            <td className="px-4 py-2 text-muted-foreground">
                              {entry.resource_type}
                              {entry.resource_id ? (
                                <span className="ml-1 font-mono text-xs">
                                  {entry.resource_id.slice(0, 8)}…
                                </span>
                              ) : null}
                            </td>
                            <td className="max-w-[280px] truncate px-4 py-2 font-mono text-xs text-muted-foreground">
                              {Object.keys(entry.metadata).length > 0
                                ? JSON.stringify(entry.metadata)
                                : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          </Panel>
        )}

        {isAdmin && (
          <Panel>
            <div className="flex items-start gap-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
                <Shield className="h-5 w-5 text-accent" />
              </div>
              <div className="flex-1">
                <h2 className="font-display text-base font-medium text-foreground">Compliance</h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                  GDPR-style data export and deletion requests — logged to the audit trail.
                </p>

                {exportStatus && (
                  <p className="mt-4 rounded-lg bg-success/10 px-4 py-3 text-sm text-success">
                    {exportStatus}
                  </p>
                )}

                <div className="mt-4 flex flex-wrap gap-3">
                  <Button
                    variant="secondary"
                    disabled={exportMutation.isPending}
                    onClick={() => {
                      setExportStatus(null);
                      exportMutation.mutate();
                    }}
                  >
                    {exportMutation.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <>
                        <Download className="h-4 w-4" />
                        Export org data (JSON)
                      </>
                    )}
                  </Button>
                  <Button
                    variant="ghost"
                    className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                    onClick={() => setShowDeleteConfirm(true)}
                  >
                    <Trash2 className="h-4 w-4" />
                    Request data deletion
                  </Button>
                </div>

                {exportMutation.isError && (
                  <p className="mt-2 text-xs text-destructive">
                    {exportMutation.error instanceof Error
                      ? exportMutation.error.message
                      : "Export failed"}
                  </p>
                )}

                {showDeleteConfirm && (
                  <div className="mt-4 rounded-lg border border-destructive/30 bg-destructive/5 p-4">
                    <div className="flex items-start gap-3">
                      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-destructive" />
                      <div className="flex-1">
                        <h3 className="text-sm font-medium text-foreground">
                          Confirm data deletion request
                        </h3>
                        <p className="mt-1 text-sm text-muted-foreground">
                          This submits a deletion request for your organization&apos;s data. It is
                          logged and processed per your retention policy — this action cannot be
                          undone from the UI.
                        </p>
                        <textarea
                          value={deleteReason}
                          onChange={(e) => setDeleteReason(e.target.value)}
                          placeholder="Optional reason (max 2000 chars)"
                          rows={3}
                          className="mt-3 w-full rounded-lg border border-border/60 bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-1"
                        />
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button
                            className="bg-destructive text-destructive-foreground hover:opacity-90"
                            disabled={deletionMutation.isPending}
                            onClick={() => deletionMutation.mutate()}
                          >
                            {deletionMutation.isPending ? (
                              <Loader2 className="h-4 w-4 animate-spin" />
                            ) : (
                              "Submit deletion request"
                            )}
                          </Button>
                          <Button
                            variant="secondary"
                            disabled={deletionMutation.isPending}
                            onClick={() => {
                              setShowDeleteConfirm(false);
                              setDeleteReason("");
                            }}
                          >
                            Cancel
                          </Button>
                        </div>
                        {deletionMutation.isError && (
                          <p className="mt-2 text-xs text-destructive">
                            {deletionMutation.error instanceof Error
                              ? deletionMutation.error.message
                              : "Request failed"}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </Panel>
        )}

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <Database className="h-5 w-5 text-accent" />
            </div>
            <div className="flex flex-1 flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="font-display text-base font-medium text-foreground">Data sources</h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                  Bring your own data subscriptions. Credentials are encrypted and private to your
                  organization.
                </p>
              </div>
              <ButtonLink
                href="/settings/data-sources"
                variant="secondary"
                data-testid="settings-data-sources-link"
              >
                Manage data sources
              </ButtonLink>
            </div>
          </div>
        </Panel>

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <Key className="h-5 w-5 text-accent" />
            </div>
            <div className="flex-1">
              <h2 className="font-display text-base font-medium text-foreground">API keys</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                Scoped keys for programmatic run creation and read access.
              </p>
              <p className="mt-4 rounded-lg border border-dashed border-border/60 bg-background/50 px-4 py-3 font-mono text-xs text-muted-foreground">
                No keys configured
              </p>
            </div>
          </div>
        </Panel>

        <Panel>
          <div className="flex items-start gap-4">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
              <Shield className="h-5 w-5 text-accent" />
            </div>
            <div className="flex-1">
              <h2 className="font-display text-base font-medium text-foreground">Authentication</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                Production uses Clerk session tokens sent as Bearer credentials to the Quorum API.
              </p>
              <p className="mt-4 rounded-lg border border-dashed border-border/60 bg-background/50 px-4 py-3 font-mono text-xs text-muted-foreground">
                {emailLabel}
              </p>
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-[40vh] items-center justify-center text-muted-foreground">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" />
          Loading settings…
        </div>
      }
    >
      <SettingsContent />
    </Suspense>
  );
}
