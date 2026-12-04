import AdminShell from "@/components/admin/AdminShell";
import MarketsConfigView from "@/components/admin/MarketsConfigView";

export default function AdminMarketsPage() {
  return (
    <AdminShell
      title="Markets & Districts"
      description="Manage country rollout gates, the country-by-niche matrix, and curated discovery districts per city."
    >
      <MarketsConfigView />
    </AdminShell>
  );
}
