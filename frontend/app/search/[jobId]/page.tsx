"use client";

import { Suspense } from "react";
import { useParams } from "next/navigation";
import AuthGuard from "@/components/auth/AuthGuard";
import JobProgressView from "@/components/search/JobProgressView";

function SearchJobContent() {
  const params = useParams();
  const jobId = params.jobId as string;

  return (
    <AuthGuard>
      <JobProgressView jobId={jobId} />
    </AuthGuard>
  );
}

export default function SearchJobPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-gray-50 text-sm text-gray-500">
          Loading search job...
        </div>
      }
    >
      <SearchJobContent />
    </Suspense>
  );
}
