import type { Metadata } from "next";
import AuthGuard from "@/components/auth/AuthGuard";
import SearchForm from "@/components/search/SearchForm";

export const metadata: Metadata = {
  title: "New Search | CodeCelix Lead Finder",
};

export default function Home() {
  return (
    <AuthGuard>
      <SearchForm />
    </AuthGuard>
  );
}
