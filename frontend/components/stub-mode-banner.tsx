import { AlertTriangle } from "lucide-react";

export function StubModeBanner() {
  return (
    <div
      data-testid="stub-mode-banner"
      role="status"
      className="flex items-start gap-3 rounded-xl border border-warning/30 bg-warning/8 px-5 py-4 shadow-panel"
    >
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-warning/15">
        <AlertTriangle className="h-4 w-4 text-warning" aria-hidden />
      </div>
      <div>
        <p className="text-sm font-medium text-warning">Stub mode active</p>
        <p className="mt-1 text-sm leading-relaxed text-warning/80">
          No live LLM keys configured — outputs are deterministic placeholders, not real conviction.
          Never ship stub theses to clients or IC without review.
        </p>
      </div>
    </div>
  );
}
