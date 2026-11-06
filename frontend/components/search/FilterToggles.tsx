"use client";

import {
  BadgeCheck,
  Bot,
  Download,
  Globe2,
  MessageCircle,
  type LucideIcon,
} from "lucide-react";
import type { SearchFilters } from "@/types/search";

interface Props {
  filters: SearchFilters;
  onChange: (key: keyof SearchFilters, value: boolean) => void;
}

const OPTIONS: Array<{
  key: keyof SearchFilters;
  label: string;
  hint: string;
  icon: LucideIcon;
}> = [
  {
    key: "whatsapp_confirmed_only",
    label: "WhatsApp confirmed only",
    hint: "Only leads where the number is published on the business website.",
    icon: BadgeCheck,
  },
  {
    key: "no_chatbot_only",
    label: "Only websites without chatbot",
    hint: "Higher-intent prospects that are not already using a chat widget.",
    icon: Bot,
  },
  {
    key: "manual_whatsapp_only",
    label: "Only manual WhatsApp",
    hint: "Businesses publishing a number without automation vendor signals.",
    icon: MessageCircle,
  },
  {
    key: "website_required",
    label: "Website required",
    hint: "Skip businesses that have no website to inspect.",
    icon: Globe2,
  },
  {
    key: "exclude_previously_exported",
    label: "Exclude leads I already exported",
    hint: "Avoid paying for and reviewing the same businesses twice.",
    icon: Download,
  },
];

export default function FilterToggles({ filters, onChange }: Props) {
  const activeCount = Object.values(filters).filter(Boolean).length;

  return (
    <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xl shadow-slate-900/5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-sm font-bold text-blue-600 ring-1 ring-blue-100">
            4
          </span>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Refine results</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Optional filters applied while leads are accepted.
            </p>
          </div>
        </div>
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-500">
          {activeCount} {activeCount === 1 ? "filter" : "filters"} on
        </span>
      </div>

      <div className="mt-5 grid gap-2 sm:grid-cols-2">
        {OPTIONS.map((option) => {
          const active = filters[option.key];
          const Icon = option.icon;
          return (
            <button
              key={option.key}
              type="button"
              role="switch"
              aria-checked={active}
              aria-label={option.label}
              onClick={() => onChange(option.key, !active)}
              className={`group flex items-start gap-3 rounded-xl border p-3 text-left transition-all ${
                active
                  ? "border-blue-500 bg-blue-50/70"
                  : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <span
                className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors ${
                  active
                    ? "bg-blue-600 text-white"
                    : "bg-slate-100 text-slate-500 group-hover:bg-slate-200"
                }`}
              >
                <Icon size={15} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-start justify-between gap-2">
                  <span className="text-xs font-semibold leading-5 text-slate-800">
                    {option.label}
                  </span>
                  <span
                    className={`relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors ${
                      active ? "border-blue-600 bg-blue-600" : "border-slate-300 bg-slate-200"
                    }`}
                  >
                    <span
                      className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform ${
                        active ? "translate-x-[18px]" : "translate-x-0.5"
                      }`}
                    />
                  </span>
                </span>
                <span className="mt-0.5 block text-[11px] leading-4 text-slate-500">
                  {option.hint}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
