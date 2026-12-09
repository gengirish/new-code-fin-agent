/**
 * Agent step times (QA D6).
 *
 * A step shows the moment it finished: the API's `completed_at` (ISO 8601 UTC),
 * rendered in IST as 24-hour HH:mm:ss. Never the time the page rendered or the
 * stream was replayed, and never a time parsed out of an id. A missing or
 * date-only value is unknown and shows "—".
 */

type StepLike = { step_order?: number | null; completed_at?: string | null };

// Date and time with an explicit zone: 2026-12-09T02:00:00Z / +00:00 / +05:30.
const ISO_DATETIME_WITH_ZONE =
  /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$/i;

export function parseStepTimestamp(value: string | null | undefined): Date | null {
  if (!value) return null;
  const text = value.trim();
  if (!ISO_DATETIME_WITH_ZONE.test(text)) return null;
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? null : date;
}

const IST_TIME = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

export function formatStepTimeIST(date: Date | null): string {
  return date ? IST_TIME.format(date) : "—";
}

export function stepTimeLabel(step: StepLike): string {
  return formatStepTimeIST(parseStepTimestamp(step.completed_at));
}

/** Execution order (step_order), stable for ties; steps without an order go last. */
export function sortStepsByOrder<T extends StepLike>(steps: readonly T[]): T[] {
  return steps
    .map((step, index) => ({ step, index }))
    .sort((a, b) => {
      const ao = a.step.step_order ?? Number.POSITIVE_INFINITY;
      const bo = b.step.step_order ?? Number.POSITIVE_INFINITY;
      return ao === bo ? a.index - b.index : ao - bo;
    })
    .map(({ step }) => step);
}
