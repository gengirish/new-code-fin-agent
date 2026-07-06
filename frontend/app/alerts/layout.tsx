import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Alerts",
  description:
    "Thesis-change notifications from watchlist autopilot — conviction and stance shifts on re-run.",
};

export default function AlertsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
