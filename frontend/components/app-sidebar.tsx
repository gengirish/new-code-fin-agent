"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  BookOpen,
  ChevronRight,
  FileText,
  Eye,
  LayoutDashboard,
  Radio,
  Settings,
  Sparkles,
} from "lucide-react";

import { AuthControls } from "@/components/auth-controls";
import { ThemeToggle } from "@/components/theme-toggle";
import { listAlerts } from "@/lib/api";
import { useAuthReady } from "@/lib/auth-ready-context";
import { cn } from "@/lib/utils";

const navItems = [
  { href: "/", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/war-room", label: "War Room", icon: Radio },
  { href: "/journal", label: "Journal", icon: BookOpen },
  { href: "/watchlists", label: "Watchlists", icon: Eye },
  { href: "/documents", label: "Research docs", icon: FileText },
  { href: "/alerts", label: "Alerts", icon: Bell },
  { href: "/settings", label: "Settings", icon: Settings },
];

interface AppSidebarProps {
  className?: string;
  onNavigate?: () => void;
}

function AlertNavBadge() {
  const { isLoaded, isSignedIn } = useAuthReady();

  const alertsQuery = useQuery({
    queryKey: ["alerts"],
    queryFn: listAlerts,
    enabled: isLoaded && isSignedIn,
    staleTime: 60_000,
  });
  const unreadAlerts =
    alertsQuery.data?.items.filter((a) => !a.acknowledged_at).length ?? 0;

  if (unreadAlerts <= 0) {
    return null;
  }

  return (
    <span className="rounded-full bg-accent px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-accent-foreground">
      {unreadAlerts > 99 ? "99+" : unreadAlerts}
    </span>
  );
}

export function AppSidebar({ className, onNavigate }: AppSidebarProps) {
  const pathname = usePathname();

  return (
    <aside
      className={cn(
        "fixed inset-y-0 left-0 z-40 flex w-[260px] flex-col border-r border-border/60 bg-surface/95 backdrop-blur-xl",
        className,
      )}
    >
      <div className="flex h-16 items-center gap-3 border-b border-border/60 px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/15 ring-1 ring-accent/30">
          <Sparkles className="h-4 w-4 text-accent" strokeWidth={2} />
        </div>
        <div>
          <Link
            href="/"
            onClick={onNavigate}
            className="font-display text-lg font-medium tracking-tight text-foreground"
          >
            Quorum
          </Link>
          <p className="text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
            Research OS
          </p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-3">
        {navItems.map(({ href, label, icon: Icon, exact }) => {
          const active = exact
            ? pathname === href
            : pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              onClick={onNavigate}
              className={cn(
                "group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-all active:scale-[0.98]",
                active
                  ? "bg-accent/12 text-foreground ring-1 ring-accent/25"
                  : "text-muted-foreground hover:bg-surface-raised hover:text-foreground",
              )}
            >
              <Icon
                className={cn(
                  "h-4 w-4 shrink-0",
                  active ? "text-accent" : "text-muted group-hover:text-foreground",
                )}
              />
              <span className="flex-1 font-medium">{label}</span>
              {href === "/alerts" && <AlertNavBadge />}
              {active && <ChevronRight className="h-3.5 w-3.5 text-accent/70" />}
            </Link>
          );
        })}
      </nav>

      <div className="space-y-4 border-t border-border/60 p-4">
        <ThemeToggle />
        <AuthControls />
        <p
          data-testid="compliance-disclaimer"
          className="text-[10px] leading-relaxed text-muted-foreground"
        >
          Not investment advice. Research tooling for documented, auditable theses.
        </p>
      </div>
    </aside>
  );
}
