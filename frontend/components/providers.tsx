"use client";

import { ClerkProvider, useAuth, useOrganization } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { syncAuthOrg } from "@/lib/api";
import { AuthReadyProvider } from "@/lib/auth-ready-context";
import { isClerkPublishableKeySet } from "@/lib/clerk-config";
import { setClerkTokenGetter } from "@/lib/auth";
import { PostHogIdentify } from "@/components/posthog-identify";
import { initPostHog } from "@/lib/analytics";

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

  useEffect(() => {
    if (!isLoaded || !isSignedIn || !orgLoaded || !organization?.id) return;

    void syncAuthOrg({
      org_name: organization.name,
      org_slug: organization.slug ?? undefined,
    })
      .then(() => {
        void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      })
      .catch(() => {
        /* /auth/me auto-provisions on first API call if sync fails */
      });
  }, [isLoaded, isSignedIn, orgLoaded, organization, queryClient]);

  return null;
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

  const clerkEnabled = isClerkPublishableKeySet();

  return (
    <QueryClientProvider client={queryClient}>
      {clerkEnabled ? (
        <ClerkProvider>
          <ClerkTokenBridge />
          <ClerkOrgBootstrap />
          <PostHogIdentify />
          <AuthReadyProvider clerkEnabled>{children}</AuthReadyProvider>
        </ClerkProvider>
      ) : (
        <AuthReadyProvider clerkEnabled={false}>{children}</AuthReadyProvider>
      )}
    </QueryClientProvider>
  );
}
