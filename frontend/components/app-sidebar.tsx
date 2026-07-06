"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  ChevronRight,
  LayoutDashboard,
  Radio,
  Settings,
  Sparkles,
} from "lucide-react";

import { AuthControls } from "@/components/auth-controls";
import { cn } from "@/lib/utils";

const navItems = [
  { href: "/", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/war-room", label: "War Room", icon: Radio },
  { href: "/journal", label: "Journal", icon: BookOpen },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppSidebar() {
  const pathname = usePathname();

  return (
    <aside className="fixed inset-y-0 left-0 z-40 flex w-[260px] flex-col border-r border-border/60 bg-surface/95 backdrop-blur-xl">
      <div className="flex h-16 items-center gap-3 border-b border-border/60 px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/15 ring-1 ring-accent/30">
          <Sparkles className="h-4 w-4 text-accent" strokeWidth={2} />
        </div>
        <div>
          <Link href="/" className="font-display text-lg font-medium tracking-tight text-foreground">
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
              {active && <ChevronRight className="h-3.5 w-3.5 text-accent/70" />}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border/60 p-4 space-y-4">
        <AuthControls />
        <p data-testid="compliance-disclaimer" className="text-[10px] leading-relaxed text-muted-foreground">
          Not investment advice. Research tooling for documented, auditable theses.
        </p>
      </div>
    </aside>
  );
}
