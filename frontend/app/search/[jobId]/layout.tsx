import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Live Scan" };

export default function SearchJobLayout({ children }: { children: ReactNode }) {
  return children;
}
