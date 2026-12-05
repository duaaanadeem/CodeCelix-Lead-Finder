import type { Metadata } from "next";
import AdminShell from "@/components/admin/AdminShell";
import ChatbotSignaturesView from "@/components/admin/ChatbotSignaturesView";

export const metadata: Metadata = {
  title: "Admin · Chatbot Signatures",
};

export default function AdminSignaturesPage() {
  return (
    <AdminShell
      title="Chatbot Signatures"
      description="Add or enable vendor detection patterns across script sources, JS globals, DOM selectors, and hosts."
    >
      <ChatbotSignaturesView />
    </AdminShell>
  );
}
