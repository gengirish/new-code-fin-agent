import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Research documents",
  description:
    "Upload broker research, expert-call notes and memos so analysts can cite them with page-level provenance.",
};

export default function DocumentsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
