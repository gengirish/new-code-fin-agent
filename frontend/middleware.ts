import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";

const isPublicRoute = createRouteMatcher(["/", "/sign-in(.*)", "/sign-up(.*)", "/pricing"]);
const isProtectedRoute = createRouteMatcher([
  "/war-room(.*)",
  "/journal(.*)",
  "/watchlists(.*)",
  "/alerts(.*)",
  "/settings(.*)",
]);

export default clerkMiddleware(async (auth, req) => {
  // Playwright E2E uses dev auth tokens — skip Clerk gate when explicitly enabled.
  if (process.env.NEXT_PUBLIC_E2E_BYPASS_CLERK === "1") {
    return;
  }
  if (isProtectedRoute(req) && !isPublicRoute(req)) {
    await auth.protect();
  }
});

export const config = {
  matcher: [
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
    "/__clerk/:path*",
  ],
};
