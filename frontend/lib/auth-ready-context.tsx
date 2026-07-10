"use client";

import { useAuth } from "@clerk/nextjs";
import { createContext, useContext } from "react";

import { getDevAuthToken } from "@/lib/auth";

export type AuthReadyState = {
  isLoaded: boolean;
  isSignedIn: boolean;
};

const AuthReadyContext = createContext<AuthReadyState>({
  isLoaded: false,
  isSignedIn: false,
});

function ClerkAuthReadyBridge({ children }: { children: React.ReactNode }) {
  const { isLoaded, isSignedIn } = useAuth();
  return (
    <AuthReadyContext.Provider value={{ isLoaded, isSignedIn: !!isSignedIn }}>
      {children}
    </AuthReadyContext.Provider>
  );
}

function DevAuthReadyBridge({ children }: { children: React.ReactNode }) {
  const hasDev = Boolean(getDevAuthToken());
  return (
    <AuthReadyContext.Provider value={{ isLoaded: true, isSignedIn: hasDev }}>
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
