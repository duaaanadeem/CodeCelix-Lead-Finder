import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Lead Results" };

export default function ResultsJobLayout({ children }: { children: ReactNode }) {
  return children;
}
