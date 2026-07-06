import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Pricing",
  description:
    "Seat-based plans for boutique investment teams — Free, Pro, and Enterprise with audit-ready research tooling.",
};

export default function PricingLayout({ children }: { children: React.ReactNode }) {
  return children;
}
