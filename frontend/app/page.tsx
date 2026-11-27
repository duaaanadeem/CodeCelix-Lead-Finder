import AuthGuard from "@/components/auth/AuthGuard";
import SearchForm from "@/components/search/SearchForm";

export default function Home() {
  return (
    <AuthGuard>
      <SearchForm />
    </AuthGuard>
  );
}
