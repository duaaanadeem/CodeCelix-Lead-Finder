import AdminShell from "@/components/admin/AdminShell";
import UsersQuotaView from "@/components/admin/UsersQuotaView";

export default function AdminUsersPage() {
  return (
    <AdminShell
      title="Users & Quotas"
      description="View registered accounts and configure per-user daily lead caps or reset them to the global default."
    >
      <UsersQuotaView />
    </AdminShell>
  );
}
