"use client";

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { fetchCurrentUser } from "@/lib/api/auth";

interface GuestGuardProps {
  children: ReactNode;
  redirectTo?: string;
}

export default function GuestGuard({ children, redirectTo = "/" }: GuestGuardProps) {
  const router = useRouter();
  const [status, setStatus] = useState<"checking" | "guest" | "authenticated">("checking");

  useEffect(() => {
    let active = true;

    fetchCurrentUser()
      .then(() => {
        if (!active) return;
        setStatus("authenticated");
        router.replace(redirectTo || "/");
      })
      .catch(() => {
        if (!active) return;
        setStatus("guest");
      });

    return () => {
      active = false;
    };
  }, [redirectTo, router]);

  if (status !== "guest") {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-slate-50 p-8 text-slate-500">
        <Loader2 size={24} className="animate-spin text-blue-600" />
        <p className="text-sm font-medium">
          {status === "authenticated" ? "Redirecting to dashboard..." : "Checking session..."}
        </p>
      </div>
    );
  }

  return <>{children}</>;
}
