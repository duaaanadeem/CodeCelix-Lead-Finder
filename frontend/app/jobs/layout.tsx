import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Scan History" };

export default function JobsLayout({ children }: { children: ReactNode }) {
  return children;
}
