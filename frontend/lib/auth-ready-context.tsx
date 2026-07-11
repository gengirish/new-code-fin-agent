"use client";

import { useAuth, useOrganization } from "@clerk/nextjs";
import { createContext, useContext } from "react";

import { getDevAuthToken } from "@/lib/auth";
import { isClerkPublishableKeySet } from "@/lib/clerk-config";

export type AuthReadyState = {
  isLoaded: boolean;
  isSignedIn: boolean;
  hasOrganization: boolean;
  clerkEnabled: boolean;
};

const AuthReadyContext = createContext<AuthReadyState>({
  isLoaded: false,
  isSignedIn: false,
  hasOrganization: false,
  clerkEnabled: false,
});

function ClerkAuthReadyBridge({ children }: { children: React.ReactNode }) {
  const { isLoaded, isSignedIn } = useAuth();
  const { isLoaded: orgLoaded, organization } = useOrganization();
  return (
    <AuthReadyContext.Provider
      value={{
        isLoaded: isLoaded && orgLoaded,
        isSignedIn: !!isSignedIn,
        hasOrganization: !!organization?.id,
        clerkEnabled: true,
      }}
    >
      {children}
    </AuthReadyContext.Provider>
  );
}

function DevAuthReadyBridge({ children }: { children: React.ReactNode }) {
  const hasDev = Boolean(getDevAuthToken());
  return (
    <AuthReadyContext.Provider
      value={{
        isLoaded: true,
        isSignedIn: hasDev,
        hasOrganization: hasDev,
        clerkEnabled: false,
      }}
    >
      {children}
    </AuthReadyContext.Provider>
  );
}

export function AuthReadyProvider({
  clerkEnabled,
  children,
}: {
  clerkEnabled: boolean;
  children: React.ReactNode;
}) {
  if (clerkEnabled) {
    return <ClerkAuthReadyBridge>{children}</ClerkAuthReadyBridge>;
  }
  return <DevAuthReadyBridge>{children}</DevAuthReadyBridge>;
}

export function useAuthReady(): AuthReadyState {
  return useContext(AuthReadyContext);
}

export function useApiReady(): boolean {
  const { isLoaded, isSignedIn, hasOrganization, clerkEnabled } = useAuthReady();
  if (!isLoaded) return false;
  if (!clerkEnabled) return isSignedIn;
  return isSignedIn && hasOrganization;
}
