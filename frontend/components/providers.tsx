"use client";

import { ClerkProvider, useAuth, useOrganization } from "@clerk/nextjs";
import { dark } from "@clerk/themes";
import { useQueryClient } from "@tanstack/react-query";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { syncAuthOrg } from "@/lib/api";
import { AuthReadyProvider } from "@/lib/auth-ready-context";
import { isClerkClientEnabled } from "@/lib/clerk-config";
import { setClerkTokenGetter } from "@/lib/auth";
import { PostHogIdentify } from "@/components/posthog-identify";
import { initPostHog } from "@/lib/analytics";
import { ThemeProvider, useTheme } from "@/lib/theme";

function ClerkTokenBridge() {
  const { getToken, isLoaded, isSignedIn } = useAuth();
  const { organization, isLoaded: orgLoaded } = useOrganization();

  useEffect(() => {
    setClerkTokenGetter(async () => {
      if (!isLoaded || !isSignedIn) return null;
      if (orgLoaded && organization?.id) {
        return getToken({ organizationId: organization.id });
      }
      return getToken();
    });
    return () => setClerkTokenGetter(null);
  }, [getToken, isLoaded, isSignedIn, orgLoaded, organization?.id]);

  return null;
}

function ClerkOrgBootstrap() {
  const { isLoaded, isSignedIn } = useAuth();
  const { organization, isLoaded: orgLoaded } = useOrganization();
  const queryClient = useQueryClient();

  // Primitive deps: the Clerk organization object changes identity on unrelated
  // updates, which re-ran this effect and synced twice per load (QA D8).
  const orgId = organization?.id;
  const orgName = organization?.name;
  const orgSlug = organization?.slug ?? undefined;

  useEffect(() => {
    if (!isLoaded || !isSignedIn || !orgLoaded || !orgId) return;

    void syncAuthOrg({
      org_name: orgName,
      org_slug: orgSlug,
    })
      .then(() => {
        void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      })
      .catch(() => {
        /* /auth/me auto-provisions on first API call if sync fails */
      });
  }, [isLoaded, isSignedIn, orgLoaded, orgId, orgName, orgSlug, queryClient]);

  return null;
}

/**
 * Clerk parses these to derive its own color scales, so they must be literal
 * colors — `var(--token)` references break its math. Keep in sync with the
 * token values in app/globals.css.
 */
const CLERK_DARK_VARS = {
  colorPrimary: "hsl(43, 72%, 52%)",
  colorPrimaryForeground: "hsl(220, 24%, 6%)",
  colorBackground: "hsl(220, 18%, 8%)",
  colorForeground: "hsl(40, 20%, 96%)",
  colorMutedForeground: "hsl(220, 10%, 62%)",
  colorInput: "hsl(220, 16%, 11%)",
  colorInputForeground: "hsl(40, 20%, 96%)",
  colorBorder: "hsl(220, 12%, 18%)",
  colorDanger: "hsl(0, 72%, 58%)",
  colorSuccess: "hsl(158, 48%, 44%)",
  colorWarning: "hsl(43, 90%, 62%)",
  borderRadius: "0.5rem",
} as const;

const CLERK_LIGHT_VARS = {
  colorPrimary: "hsl(43, 76%, 30%)",
  colorPrimaryForeground: "hsl(40, 30%, 98%)",
  colorBackground: "hsl(0, 0%, 100%)",
  colorForeground: "hsl(220, 24%, 10%)",
  colorMutedForeground: "hsl(220, 10%, 38%)",
  colorInput: "hsl(40, 20%, 96%)",
  colorInputForeground: "hsl(220, 24%, 10%)",
  colorBorder: "hsl(220, 12%, 86%)",
  colorDanger: "hsl(0, 70%, 42%)",
  colorSuccess: "hsl(158, 48%, 30%)",
  colorWarning: "hsl(38, 78%, 34%)",
  borderRadius: "0.5rem",
} as const;

/**
 * Clerk renders its own chrome; without this it ships light widgets into the
 * dark shell. Binding appearance.theme keeps the account UI in the active theme.
 */
function ThemedClerkProvider({ children }: { children: React.ReactNode }) {
  const { resolved } = useTheme();

  return (
    <ClerkProvider
      appearance={{
        theme: resolved === "dark" ? dark : undefined,
        variables: resolved === "dark" ? CLERK_DARK_VARS : CLERK_LIGHT_VARS,
      }}
    >
      {children}
    </ClerkProvider>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: 1,
          },
        },
      }),
  );

  useEffect(() => {
    initPostHog();
  }, []);

  const clerkEnabled = isClerkClientEnabled();

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        {clerkEnabled ? (
          <ThemedClerkProvider>
            <ClerkTokenBridge />
            <ClerkOrgBootstrap />
            <PostHogIdentify />
            <AuthReadyProvider clerkEnabled>{children}</AuthReadyProvider>
          </ThemedClerkProvider>
        ) : (
          <AuthReadyProvider clerkEnabled={false}>{children}</AuthReadyProvider>
        )}
      </ThemeProvider>
    </QueryClientProvider>
  );
}
