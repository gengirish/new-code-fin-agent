"use client";

import {
  OrganizationSwitcher,
  Show,
  SignInButton,
  SignUpButton,
  UserButton,
} from "@clerk/nextjs";

import { isClerkPublishableKeySet } from "@/lib/clerk-config";

export function AuthControls() {
  if (!isClerkPublishableKeySet()) {
    return (
      <p className="text-xs text-muted-foreground">
        Sign-in is not configured in this environment.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <Show when="signed-out">
        <div className="flex flex-col gap-2">
          <SignInButton mode="redirect">
            <button
              type="button"
              className="w-full rounded-lg border border-border/80 bg-surface-raised px-3 py-2 text-sm font-medium text-foreground transition-colors hover:bg-border/30"
            >
              Sign in
            </button>
          </SignInButton>
          <SignUpButton mode="redirect">
            <button
              type="button"
              className="w-full rounded-lg bg-accent px-3 py-2 text-sm font-medium text-accent-foreground transition-all hover:brightness-110"
            >
              Sign up
            </button>
          </SignUpButton>
        </div>
      </Show>
      <Show when="signed-in">
        <div className="space-y-3">
          <OrganizationSwitcher
            hidePersonal
            appearance={{
              elements: {
                rootBox: "w-full",
                organizationSwitcherTrigger:
                  "w-full justify-between rounded-lg border border-border/80 bg-surface-raised px-3 py-2 text-sm",
              },
            }}
          />
          <div className="flex items-center gap-2">
            <UserButton
              appearance={{
                elements: {
                  avatarBox: "h-8 w-8",
                },
              }}
            />
            <span className="text-xs text-muted-foreground">Account</span>
          </div>
        </div>
      </Show>
    </div>
  );
}
