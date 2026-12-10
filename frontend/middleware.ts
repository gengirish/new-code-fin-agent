import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

import { isClerkFullyConfigured } from "@/lib/clerk-config";

const isPublicRoute = createRouteMatcher(["/", "/sign-in(.*)", "/sign-up(.*)", "/pricing", "/compare(.*)"]);
const isProtectedRoute = createRouteMatcher([
  "/war-room(.*)",
  "/journal(.*)",
  "/watchlists(.*)",
  "/alerts(.*)",
  "/documents(.*)",
  "/settings(.*)",
]);

const protectedRouteHandler = clerkMiddleware(async (auth, req) => {
  if (isProtectedRoute(req) && !isPublicRoute(req)) {
    await auth.protect();
  }
});

function passthroughMiddleware(_req: NextRequest) {
  return NextResponse.next();
}

// Avoid MIDDLEWARE_INVOCATION_FAILED when Clerk env vars are unset on Vercel preview/prod.
// Playwright local E2E sets NEXT_PUBLIC_E2E_BYPASS_CLERK=1 in playwright.config webServer env.
export default isClerkFullyConfigured() && process.env.NEXT_PUBLIC_E2E_BYPASS_CLERK?.trim() !== "1"
  ? protectedRouteHandler
  : passthroughMiddleware;

export const config = {
  matcher: [
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
    "/__clerk/:path*",
  ],
};
