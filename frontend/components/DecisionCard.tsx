"use client";

import { useState } from "react";
import {
  ClaimPayoutResult,
  ClaimPayoutResultSchema,
  ClaimResultStatus,
} from "@/schemas/claim";

export type AdjusterAction = "approve" | "deny" | "escalate";

interface DecisionCardProps {
  decision: ClaimPayoutResult;
  onAction?: (action: AdjusterAction, claimId: string) => void;
}

const STATUS_BADGE_STYLES: Record<
  ClaimResultStatus,
  { label: string; className: string }
> = {
  approved: {
    label: "Approved",
    className: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200",
  },
  denied: {
    label: "Denied",
    className: "bg-rose-50 text-rose-700 ring-1 ring-rose-200",
  },
  needs_human_review: {
    label: "Needs Human Review",
    className: "bg-amber-50 text-amber-800 ring-1 ring-amber-200",
  },
  blocked_suspicious: {
    label: "Blocked (Suspicious)",
    className: "bg-red-50 text-red-800 ring-1 ring-red-200",
  },
};

const ACTION_LABELS: Record<AdjusterAction, string> = {
  approve: "Approved by adjuster",
  deny: "Denied by adjuster",
  escalate: "Sent to Senior Auditor",
};

function formatUsd(amount: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
}

export function DecisionCard({ decision, onAction }: DecisionCardProps) {
  const [selectedAction, setSelectedAction] = useState<AdjusterAction | null>(
    null
  );

  const parsed = ClaimPayoutResultSchema.safeParse(decision);
  if (!parsed.success) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
        Unable to render decision card: streamed result failed schema validation.
      </div>
    );
  }

  const data = parsed.data;
  const badge = STATUS_BADGE_STYLES[data.status];

  const handleAction = (action: AdjusterAction) => {
    setSelectedAction(action);
    onAction?.(action, data.claim_id);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-slate-500">Claim ID</p>
          <p className="text-base font-semibold text-slate-950">
            {data.claim_id}
          </p>
        </div>
        <span
          className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold ${badge.className}`}
        >
          {badge.label}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-slate-200/80 bg-slate-50/70 p-3">
          <p className="text-[11px] font-medium text-slate-500">Total Bill</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">
            {formatUsd(data.total_user_bill)}
          </p>
        </div>
        <div className="rounded-lg border border-slate-200/80 bg-slate-50/70 p-3">
          <p className="text-[11px] font-medium text-slate-500">Policy Share</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">
            {formatUsd(data.starting_policy_share)}
          </p>
        </div>
        <div className="rounded-lg border border-slate-200/80 bg-slate-50/70 p-3">
          <p className="text-[11px] font-medium text-slate-500">Visit Fee</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">
            {formatUsd(data.visit_fee)}
          </p>
        </div>
        <div className="rounded-lg border border-cyan-200 bg-cyan-50/70 p-3">
          <p className="text-[11px] font-medium text-cyan-800">
            Insurance Pay
          </p>
          <p className="mt-1 text-sm font-bold text-cyan-950">
            {formatUsd(data.insurance_pay)}
          </p>
        </div>
      </div>

      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          Rule &amp; Math Checks
        </h3>
        <ul className="mt-2 space-y-1.5">
          {data.checks_done.map((check, index) => (
            <li
              key={`${index}-${check}`}
              className="flex items-start gap-2 text-xs text-slate-700"
            >
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-600" />
              <span>{check}</span>
            </li>
          ))}
        </ul>
      </div>

      {data.matched_policy_rules.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Policy Citations
          </h3>
          <div className="mt-2 space-y-2">
            {data.matched_policy_rules.map((rule, index) => (
              <div
                key={`${rule.policy_id}-${rule.page_number}-${index}`}
                className="rounded-lg border border-slate-200/80 bg-slate-50/60 p-2.5 text-xs"
              >
                <p className="font-semibold text-slate-800">
                  {rule.section_title} (p. {rule.page_number})
                </p>
                <p className="mt-0.5 text-slate-600">{rule.rule_text}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="border-t border-slate-100 pt-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => handleAction("approve")}
            className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700"
          >
            Approve
          </button>
          <button
            type="button"
            onClick={() => handleAction("deny")}
            className="rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-rose-700"
          >
            Deny
          </button>
          <button
            type="button"
            onClick={() => handleAction("escalate")}
            className="rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900 transition hover:bg-amber-100"
          >
            Send to Senior Auditor
          </button>
        </div>
        {selectedAction && (
          <p className="mt-2.5 text-xs font-medium text-slate-600">
            Action recorded: {ACTION_LABELS[selectedAction]} ({data.claim_id})
          </p>
        )}
      </div>
    </div>
  );
}
