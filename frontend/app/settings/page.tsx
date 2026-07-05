import { Key, Building2, Shield } from "lucide-react";

const sections = [
  {
    icon: Building2,
    title: "Organization",
    description: "Org name, seat count, and member roles — Clerk org sync coming in Phase 1 polish.",
    placeholder: "Acme Capital · 5 seats",
  },
  {
    icon: Key,
    title: "API keys",
    description: "Scoped keys for programmatic run creation and read access.",
    placeholder: "No keys configured",
  },
  {
    icon: Shield,
    title: "Dev authentication",
    description:
      "Until Clerk ships, set NEXT_PUBLIC_DEV_AUTH_TOKEN (base64url JSON with sub, org_id, role, email). API needs APP_ENV=development.",
    placeholder: "Bearer token sent on all requests",
  },
];

export default function SettingsPage() {
  return (
    <div className="max-w-2xl space-y-8">
      <div>
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Organization, API keys, and billing — stubs until Phase 6 billing ships.
        </p>
      </div>

      <div className="space-y-4">
        {sections.map(({ icon: Icon, title, description, placeholder }) => (
          <section
            key={title}
            className="rounded-lg border border-border bg-surface p-5"
          >
            <div className="flex items-start gap-3">
              <Icon className="mt-0.5 h-5 w-5 text-muted-foreground" />
              <div className="flex-1">
                <h2 className="text-sm font-medium">{title}</h2>
                <p className="mt-1 text-sm text-muted-foreground">{description}</p>
                <p className="mt-3 rounded-md border border-dashed border-border bg-background px-3 py-2 text-sm text-muted-foreground">
                  {placeholder}
                </p>
              </div>
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
