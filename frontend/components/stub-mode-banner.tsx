import { AlertTriangle } from "lucide-react";

export function StubModeBanner() {
  return (
    <div
      role="status"
      className="flex items-start gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div>
        <p className="font-medium">Stub mode</p>
        <p className="mt-0.5 text-amber-200/80">
          No LLM keys configured — outputs are deterministic placeholders, not real conviction.
        </p>
      </div>
    </div>
  );
}
