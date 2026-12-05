import type { Metadata } from "next";
import AdminShell from "@/components/admin/AdminShell";
import CostsDashboardView from "@/components/admin/CostsDashboardView";

export const metadata: Metadata = {
  title: "Admin · Costs",
};

export default function AdminCostsPage() {
  return (
    <AdminShell
      title="Cost Dashboard"
      description="Monitor provider API spend, request units, and daily cost telemetry across all search jobs."
    >
      <CostsDashboardView />
    </AdminShell>
  );
}
