"use client";

import { Clock } from "lucide-react";
import { COUNTRY_LABELS, estimateJob, NICHE_LABELS } from "@/lib/search-data";

interface Props {
  country: string;
  niche: string;
  leadCount: number;
}

export default function EstimateCard({ country, niche, leadCount }: Props) {
  const estimate = estimateJob(country, niche, leadCount);
  const ready = estimate.minutes_p90 > 0;

  return (
    <div className="overflow-hidden rounded-xl border border-blue-100 bg-gradient-to-br from-blue-50 to-cyan-50/60 p-4">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white text-blue-600 shadow-sm ring-1 ring-blue-100">
          <Clock size={16} />
        </span>
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-blue-700/80">
            Estimated runtime
          </p>
          {ready ? (
            <>
              <p className="mt-1 text-xl font-semibold tracking-tight text-slate-900">
                ~{estimate.minutes_p50}&ndash;{estimate.minutes_p90}{" "}
                <span className="text-xs font-medium text-slate-500">minutes</span>
              </p>
              <p className="mt-1 text-[11px] leading-4 text-slate-500">
                Based on typical yields for {NICHE_LABELS[niche] ?? niche} in{" "}
                {COUNTRY_LABELS[country] ?? country}. Actual time depends on WhatsApp availability
                and your filters.
              </p>
            </>
          ) : (
            <p className="mt-1 text-xs leading-5 text-slate-500">
              Select a country, niche, and lead count to see an estimate.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
