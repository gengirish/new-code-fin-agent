import type { BillingUsage, CheckoutResponse } from "./types";

/** Labeled stub checkout URL returned when Stripe is not configured. */
const STUB_CHECKOUT_HOST = "stub.quorum.local";

export const BILLING_CONTACT_EMAIL =
  process.env.NEXT_PUBLIC_BILLING_CONTACT_EMAIL ?? "hello@quorum.research";

export function isBillingStubResponse(data: CheckoutResponse): boolean {
  if (data.stub === true) return true;
  const url = data.url ?? "";
  return url.includes(STUB_CHECKOUT_HOST);
}

export function isBillingStubUsage(data: BillingUsage | undefined): boolean {
  return data?.stub === true;
}
