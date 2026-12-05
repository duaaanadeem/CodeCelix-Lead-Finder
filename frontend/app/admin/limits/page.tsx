import type { Metadata } from "next";
import AdminShell from "@/components/admin/AdminShell";
import SystemLimitsView from "@/components/admin/SystemLimitsView";

export const metadata: Metadata = {
  title: "Admin · System Limits",
};

export default function AdminLimitsPage() {
  return (
    <AdminShell
      title="System Limits"
      description="Tune runtime configuration keys stored in app_limits with instant cache invalidation."
    >
      <SystemLimitsView />
    </AdminShell>
  );
}
