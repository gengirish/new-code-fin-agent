import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Decision detail",
  description: "Thesis, dissent, measured outcomes, and lessons from the decision journal.",
};

export default function DecisionDetailLayout({ children }: { children: React.ReactNode }) {
  return children;
}
