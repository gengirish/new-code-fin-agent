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
