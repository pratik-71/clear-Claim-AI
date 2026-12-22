"use client";

import { FormEvent, useState } from "react";
import { DecisionCard } from "@/components/DecisionCard";
import {
  AdjudicationStep,
  useClaimProgressStream,
} from "@/hooks/useClaimProgressStream";

const PIPELINE_STEPS: { key: AdjudicationStep; label: string }[] = [
  { key: "started", label: "Model Routed" },
  { key: "extracted", label: "Claim Extracted" },
  { key: "math_done", label: "Math & Rules" },
  { key: "decision_card", label: "Decision Ready" },
];

export default function SubmitClaimPage() {
  const [billText, setBillText] = useState("");
  const [isAppeal, setIsAppeal] = useState(false);
  const [startingShare, setStartingShare] = useState("0.00");
  const [visitFee, setVisitFee] = useState("0.00");
  const [policyLimit, setPolicyLimit] = useState("");

  const {
    status,
    completedSteps,
    modelInfo,
    extractionInfo,
    decision,
    error,
    startStream,
    cancelStream,
    reset,
  } = useClaimProgressStream();

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!billText.trim()) return;

    await startStream({
      raw_user_bill_text: billText.trim(),
      is_appeal: isAppeal,
      remaining_starting_policy_share: startingShare || "0.00",
      visit_fee: visitFee || "0.00",
      remaining_policy_limit: policyLimit.trim() ? policyLimit.trim() : null,
    });
  };

  const statusPillLabel =
    status === "streaming"
      ? "Streaming..."
      : status === "completed"
        ? "Completed"
        : status === "error"
          ? "Error"
          : "Idle";

  return (
    <div>
      <div className="mb-7">
        <h1 className="text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">
          Submit Claim
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Check a hospital bill against the active policy rulebook and calculate payout.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <section className="rounded-xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)] lg:col-span-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="claimNotes" className="block text-xs font-medium text-slate-700">
                Hospital Bill / Claim Text
              </label>
              <textarea
                id="claimNotes"
                rows={5}
                value={billText}
                onChange={(e) => setBillText(e.target.value)}
                placeholder="Paste billed CPT items, service dates, member/policy IDs, and amounts..."
                className="mt-1.5 w-full resize-none rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
                required
              />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label htmlFor="startingShare" className="block text-xs font-medium text-slate-700">
                  Policy Share ($)
                </label>
                <input
                  id="startingShare"
                  type="number"
                  min="0"
                  step="0.01"
                  value={startingShare}
                  onChange={(e) => setStartingShare(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm text-slate-900 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
                />
              </div>
              <div>
                <label htmlFor="visitFee" className="block text-xs font-medium text-slate-700">
                  Visit Fee ($)
                </label>
                <input
                  id="visitFee"
                  type="number"
                  min="0"
                  step="0.01"
                  value={visitFee}
                  onChange={(e) => setVisitFee(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm text-slate-900 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
                />
              </div>
              <div>
                <label htmlFor="policyLimit" className="block text-xs font-medium text-slate-700">
                  Annual Cap ($)
                </label>
                <input
                  id="policyLimit"
                  type="number"
                  min="0"
                  step="0.01"
                  placeholder="Optional"
                  value={policyLimit}
                  onChange={(e) => setPolicyLimit(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={isAppeal}
                onChange={(e) => setIsAppeal(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-cyan-600 focus:ring-cyan-500"
              />
              Mark as Appeal / Reconsideration (routes to smart model + human review)
            </label>

            <div className="flex gap-2">
              <button
                type="submit"
                disabled={status === "streaming" || !billText.trim()}
                className="flex-1 rounded-lg bg-slate-950 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {status === "streaming" ? "Running..." : "Run Adjudication"}
              </button>
              {status === "streaming" ? (
                <button
                  type="button"
                  onClick={cancelStream}
                  className="rounded-lg border border-slate-200 px-3.5 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
              ) : (
                status !== "idle" && (
                  <button
                    type="button"
                    onClick={reset}
                    className="rounded-lg border border-slate-200 px-3.5 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Reset
                  </button>
                )
              )}
            </div>
          </form>
        </section>

        <section className="flex flex-col rounded-xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)] lg:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <h2 className="text-sm font-semibold text-slate-950">Decision Output</h2>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
              {statusPillLabel}
            </span>
          </div>

          {status !== "idle" && (
            <div className="mt-4 space-y-3 border-b border-slate-100 pb-4">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {PIPELINE_STEPS.map((step) => {
                  const isDone = completedSteps.includes(step.key);
                  return (
                    <div
                      key={step.key}
                      className={`rounded-lg border px-2.5 py-2 text-xs font-medium ${
                        isDone
                          ? "border-cyan-200 bg-cyan-50 text-cyan-900"
                          : "border-slate-200/80 bg-slate-50/70 text-slate-400"
                      }`}
                    >
                      {isDone ? "✓ " : "○ "}
                      {step.label}
                    </div>
                  );
                })}
              </div>

              {modelInfo && (
                <p className="text-xs text-slate-500">
                  Model: <span className="font-medium text-slate-700">{modelInfo.modelName}</span>{" "}
                  ({modelInfo.reason}) · TTFT {modelInfo.ttftMs} ms
                  {extractionInfo &&
                    ` · Extracted ${extractionInfo.lineItemCount} line item(s) for ${extractionInfo.claimId}`}
                </p>
              )}
            </div>
          )}

          {error && (
            <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
              {error}
            </div>
          )}

          {decision ? (
            <div className="mt-5">
              <DecisionCard decision={decision} />
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center py-16 text-center">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-400">
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                  <path d="M9 12h6m-6 4h4m2 5H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5.586a1 1 0 0 1 .707.293l5.414 5.414a1 1 0 0 1 .293.707V19a2 2 0 0 1-2 2Z" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </div>
              <p className="mt-3 text-sm font-medium text-slate-800">
                {status === "streaming" ? "Adjudicating claim..." : "No active claim"}
              </p>
              <p className="mt-1 max-w-xs text-xs text-slate-500">
                Submit a bill on the left to stream extracted items, policy citations, and payout math.
              </p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
