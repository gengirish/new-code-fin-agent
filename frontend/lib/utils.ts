import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Parse Redis stream entry ID (ms-sequence) into a Date. */
export function parseStreamTimestamp(streamId?: string): Date | null {
  if (!streamId) return null;
  const ms = Number.parseInt(streamId.split("-")[0] ?? "", 10);
  if (!Number.isFinite(ms) || ms <= 0) return null;
  return new Date(ms);
}

export function formatEventTime(date: Date | null, fallback?: string): string {
  if (!date) return fallback ?? "—";
  return date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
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
