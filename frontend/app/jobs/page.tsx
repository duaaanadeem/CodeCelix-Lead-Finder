"use client";

import { Suspense } from "react";
import AuthGuard from "@/components/auth/AuthGuard";
import JobHistoryView from "@/components/search/JobHistoryView";

export default function JobsHistoryPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
          Loading scan history...
        </div>
      }
    >
      <AuthGuard>
        <JobHistoryView />
      </AuthGuard>
    </Suspense>
  );
}
