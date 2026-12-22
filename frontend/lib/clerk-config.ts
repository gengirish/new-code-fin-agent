/** True when Clerk publishable key is set (safe in client bundles). */
export function isClerkPublishableKeySet(): boolean {
  return Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY?.trim());
}

/** True when both Clerk keys are set (middleware / server only). */
export function isClerkFullyConfigured(): boolean {
  return Boolean(
    isClerkPublishableKeySet() && process.env.CLERK_SECRET_KEY?.trim(),
  );
}

/**
 * True when the Playwright E2E Clerk bypass is active. Set only by the
 * playwright.config webServer env — never in a deployed environment.
 */
export function isE2eClerkBypassEnabled(): boolean {
  return process.env.NEXT_PUBLIC_E2E_BYPASS_CLERK?.trim() === "1";
}

/**
 * True when Clerk should drive client auth. The middleware already stands down
 * under the E2E bypass; the client must agree, or components gate on an
 * `isSignedIn` that the dev-token path can never satisfy while API calls
 * themselves succeed.
 */
export function isClerkClientEnabled(): boolean {
  return isClerkPublishableKeySet() && !isE2eClerkBypassEnabled();
}
