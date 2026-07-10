"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Check, Loader2, Mail } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { ApiRequestError, createBillingCheckout, getAuthMe, getBillingUsage } from "@/lib/api";
import {
  BILLING_CONTACT_EMAIL,
  isBillingStubResponse,
  isBillingStubUsage,
} from "@/lib/billing";
import { cn } from "@/lib/utils";

const tiers = [
  {
    id: "free",
    name: "Free",
    price: "$0",
    period: "forever",
    description: "Evaluate Quorum with a single analyst seat and limited runs.",
    features: [
      "5 analysis runs / month",
      "Decision journal",
      "Evidence provenance panel",
      "Community support",
    ],
    cta: "Current plan",
    action: "none" as const,
  },
  {
    id: "pro",
    name: "Pro",
    price: "$299",
    period: "/ seat / mo",
    description: "Full War Room, watchlist autopilot, and calibration flywheel.",
    features: [
      "Unlimited analysis runs",
      "Watchlist thesis alerts",
      "PDF report exports",
      "Priority email support",
      "API keys (read + write)",
    ],
    cta: "Upgrade to Pro",
    action: "checkout" as const,
    highlighted: true,
  },
  {
    id: "enterprise",
    name: "Enterprise",
    price: "Custom",
    period: "annual",
    description: "SSO, compliance exports, dedicated support, and custom SLAs.",
    features: [
      "Everything in Pro",
      "WorkOS / SAML SSO",
      "Audit log exports",
      "Dedicated success manager",
      "Custom data retention",
    ],
    cta: "Contact sales",
    action: "contact" as const,
  },
];

export default function PricingPage() {
  const [checkoutStub, setCheckoutStub] = useState(false);

  const { data: me } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: getAuthMe,
    retry: false,
  });

  const isAdmin = me?.role === "admin";

  const billingQuery = useQuery({
    queryKey: ["billing", "usage"],
    queryFn: getBillingUsage,
    enabled: isAdmin,
    retry: false,
  });

  const billingUnavailable =
    checkoutStub || isBillingStubUsage(billingQuery.data);

  const checkoutMutation = useMutation({
    mutationFn: (plan: string) => createBillingCheckout(plan),
    onSuccess: (data) => {
      if (isBillingStubResponse(data)) {
        setCheckoutStub(true);
        return;
      }
      if (data.url) {
        window.location.href = data.url;
      }
    },
  });

  function handleCheckout(plan: string) {
    checkoutMutation.mutate(plan);
  }

  return (
    <div>
      <PageHeader
        eyebrow="Plans"
        title="Pricing"
        description="Seat-based billing for boutique investment teams. Research tooling — not investment advice."
      />

      {checkoutMutation.isError && (
        <Panel className="mb-6 border-destructive/30 bg-destructive/5 animate-in">
          <p className="text-sm text-destructive">
            {checkoutMutation.error instanceof ApiRequestError &&
            checkoutMutation.error.status === 403
              ? "Admin role required to manage billing."
              : checkoutMutation.error instanceof Error
                ? checkoutMutation.error.message
                : "Checkout failed — try again or contact support."}
          </p>
        </Panel>
      )}

      <div className="grid gap-6 md:grid-cols-3 animate-in animate-in-delay-1" data-testid="pricing-tiers">
        {tiers.map((tier) => (
          <Panel
            key={tier.id}
            className={cn(
              "relative flex flex-col",
              tier.highlighted && "border-accent/40 shadow-glow ring-1 ring-accent/20",
            )}
          >
            {tier.highlighted && (
              <span className="absolute -top-3 left-5 rounded-full bg-accent px-3 py-0.5 text-[10px] font-medium uppercase tracking-wide text-accent-foreground">
                Popular
              </span>
            )}
            <div>
              <h2 className="font-display text-xl font-medium text-foreground">{tier.name}</h2>
              <div className="mt-3 flex items-baseline gap-1">
                <span className="font-display text-3xl font-medium tabular-nums">{tier.price}</span>
                <span className="text-sm text-muted-foreground">{tier.period}</span>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
                {tier.description}
              </p>
            </div>

            <ul className="mt-6 flex-1 space-y-2.5">
              {tier.features.map((feature) => (
                <li key={feature} className="flex items-start gap-2 text-sm text-foreground">
                  <Check className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
                  {feature}
                </li>
              ))}
            </ul>

            <div className="mt-8">
              {tier.action === "checkout" && billingUnavailable ? (
                <div className="space-y-2">
                  <a
                    href={`mailto:${BILLING_CONTACT_EMAIL}?subject=Pro%20plan%20inquiry`}
                    data-testid="pricing-contact-pro"
                  >
                    <Button variant="secondary" className="w-full">
                      <Mail className="h-4 w-4" />
                      Contact us
                    </Button>
                  </a>
                  <p className="text-center text-xs text-muted-foreground">
                    Self-serve checkout is unavailable in this environment.
                  </p>
                </div>
              ) : tier.action === "checkout" ? (
                <Button
                  className="w-full"
                  disabled={checkoutMutation.isPending}
                  onClick={() => handleCheckout(tier.id)}
                >
                  {checkoutMutation.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    tier.cta
                  )}
                </Button>
              ) : tier.action === "contact" ? (
                <a href={`mailto:${BILLING_CONTACT_EMAIL}?subject=Enterprise%20inquiry`}>
                  <Button variant="secondary" className="w-full">
                    <Mail className="h-4 w-4" />
                    {tier.cta}
                  </Button>
                </a>
              ) : (
                <Link href="/settings">
                  <Button variant="secondary" className="w-full" disabled>
                    {tier.cta}
                  </Button>
                </Link>
              )}
            </div>
          </Panel>
        ))}
      </div>

      <p className="mt-8 text-center text-xs text-muted-foreground">
        All plans include immutable audit logs and evidence provenance.{" "}
        <Link href="/settings" className="text-accent hover:underline">
          Manage billing in Settings
        </Link>
        .
      </p>
    </div>
  );
}
