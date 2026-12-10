import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Parse a Redis stream entry ID ("<ms>-<seq>") into a Date. Anything else,
 * such as an agent_step UUID, is not a timestamp and gives null (QA D6).
 */
export function parseStreamTimestamp(streamId?: string): Date | null {
  if (!streamId || !/^\d{10,}-\d+$/.test(streamId)) return null;
  const ms = Number(streamId.split("-")[0]);
  if (!Number.isFinite(ms) || ms <= 0) return null;
  return new Date(ms);
}

/** Event time in IST, 24-hour HH:mm:ss, whatever the viewer's locale or zone. */
export function formatEventTime(date: Date | null, fallback?: string): string {
  if (!date) return fallback ?? "—";
  return date.toLocaleTimeString("en-GB", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
}

/** DD/MM/YYYY in IST (Asia/Kolkata), the product's display convention. */
export function formatDateIST(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const date = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-GB", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}
