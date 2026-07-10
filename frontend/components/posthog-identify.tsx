"use client";

import { useAuth, useOrganization, useUser } from "@clerk/nextjs";
import { useEffect, useRef } from "react";

import { groupOrganization, identifyUser } from "@/lib/analytics";
import { isClerkPublishableKeySet } from "@/lib/clerk-config";

/** Bind Clerk user + org to PostHog for per-firm fundraising metrics. */
function PostHogIdentifyInner() {
  const { isLoaded, isSignedIn, userId } = useAuth();
  const { user } = useUser();
  const { organization, isLoaded: orgLoaded } = useOrganization();
  const lastOrgId = useRef<string | null>(null);

  useEffect(() => {
    if (!isLoaded || !isSignedIn || !userId) return;

    identifyUser(userId, {
      email: user?.primaryEmailAddress?.emailAddress,
      name: user?.fullName ?? undefined,
    });
  }, [isLoaded, isSignedIn, userId, user]);

  useEffect(() => {
    if (!isLoaded || !isSignedIn || !orgLoaded || !organization?.id) return;
    if (lastOrgId.current === organization.id) return;

    lastOrgId.current = organization.id;
    groupOrganization(organization.id, {
      name: organization.name,
      slug: organization.slug,
    });
  }, [isLoaded, isSignedIn, orgLoaded, organization]);

  return null;
}

export function PostHogIdentify() {
  if (!isClerkPublishableKeySet()) {
    return null;
  }
  return <PostHogIdentifyInner />;
}
