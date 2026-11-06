"use client";

import { useState } from "react";
import { FeedbackType } from "@/types/lead";

interface Props {
  leadId: string;
  initialFeedback?: FeedbackType | null;
  onSubmit?: (type: FeedbackType) => void;
}

const OPTIONS: { type: FeedbackType; label: string; color: string }[] = [
  { type: "CORRECT", label: "✓ Correct", color: "bg-green-600 hover:bg-green-700" },
  { type: "WRONG_WHATSAPP", label: "✗ Wrong WhatsApp", color: "bg-red-600 hover:bg-red-700" },
  { type: "WRONG_CHATBOT", label: "✗ Wrong chatbot", color: "bg-orange-600 hover:bg-orange-700" },
  { type: "NOT_RELEVANT", label: "⊘ Not relevant", color: "bg-gray-600 hover:bg-gray-700" },
];

export default function FeedbackButtons({ leadId, initialFeedback, onSubmit }: Props) {
  const [submitted, setSubmitted] = useState<FeedbackType | null>(initialFeedback ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (type: FeedbackType) => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/v1/leads/${leadId}/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ type }),
      });
      if (!res.ok) throw new Error(`Feedback failed (${res.status})`);
      setSubmitted(type);
      onSubmit?.(type);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Feedback failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2">
      <h3 className="font-semibold text-gray-700 border-b pb-1">Feedback</h3>
      <div className="flex flex-wrap gap-2">
        {OPTIONS.map(({ type, label, color }) => (
          <button key={type} onClick={() => submit(type)} disabled={busy || !!submitted} className={`${color} text-white px-3 py-1 rounded text-xs font-medium disabled:opacity-50`}>
            {submitted === type ? `${label} ✓` : label}
          </button>
        ))}
      </div>
      {error && <p className="text-red-600 text-xs">{error}</p>}
      {submitted && <p className="text-green-700 text-xs">Feedback recorded.</p>}
    </div>
  );
}