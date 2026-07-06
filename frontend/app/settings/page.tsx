import { Building2, Key, Shield } from "lucide-react";

import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";

const sections = [
  {
    icon: Building2,
    title: "Organization",
    description: "Manage members and roles via the organization switcher in the sidebar.",
    placeholder: "Clerk org sync — create an org after sign-up",
  },
  {
    icon: Key,
    title: "API keys",
    description: "Scoped keys for programmatic run creation and read access.",
    placeholder: "No keys configured",
  },
  {
    icon: Shield,
    title: "Authentication",
    description:
      "Production uses Clerk session tokens. For local E2E without Clerk, set NEXT_PUBLIC_DEV_AUTH_TOKEN with APP_ENV=development on the API.",
    placeholder: "Clerk session token sent on authenticated requests",
  },
];

export default function SettingsPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Workspace"
        title="Settings"
        description="Organization, API keys, and billing — billing ships in Phase 8."
      />

      <div className="space-y-4 animate-in animate-in-delay-1">
        {sections.map(({ icon: Icon, title, description, placeholder }) => (
          <Panel key={title}>
            <div className="flex items-start gap-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/20">
                <Icon className="h-5 w-5 text-accent" />
              </div>
              <div className="flex-1">
                <h2 className="font-display text-base font-medium text-foreground">{title}</h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{description}</p>
                <p className="mt-4 rounded-lg border border-dashed border-border/60 bg-background/50 px-4 py-3 font-mono text-xs text-muted-foreground">
                  {placeholder}
                </p>
              </div>
            </div>
          </Panel>
        ))}
      </div>
    </div>
  );
}
