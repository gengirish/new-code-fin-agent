import posthog from "posthog-js";

let initialized = false;

export function initPostHog(): void {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  if (!key || initialized) {
    return;
  }

  posthog.init(key, {
    api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST || "https://us.i.posthog.com",
    capture_pageview: true,
  });
  initialized = true;
}

export function trackEvent(
  name: string,
  props?: Record<string, unknown>,
): void {
  if (!initialized) {
    return;
  }
  posthog.capture(name, props);
}
