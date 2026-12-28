"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ClaimPayoutResult, ExtractedClaimPacket } from "@/schemas/claim";

interface ClaimAuditDetail {
  claim_id: string;
  version: number;
  paused: boolean;
  disbursed_amount: string | number;
  auditor_id: string | null;
  remaining_starting_policy_share: string | number;
  visit_fee: string | number;
  remaining_policy_limit: string | number | null;
  extracted_claim: ExtractedClaimPacket;
  payout_result: ClaimPayoutResult;
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function formatUsd(value: string | number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(Number(value));
}

export default function AuditorReviewDetailPage() {
  const params = useParams<{ claimId: string }>();
  const claimId = decodeURIComponent(params.claimId);

  const [detail, setDetail] = useState<ClaimAuditDetail | null>(null);
  const [auditorId, setAuditorId] = useState("auditor_jane");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadDetail() {
      try {
        const res = await fetch(
          `${API_BASE_URL}/api/claims/${encodeURIComponent(claimId)}/audit`
        );
        if (!res.ok) {
          throw new Error(`Could not load claim '${claimId}' (${res.status}).`);
        }
        const data = (await res.json()) as ClaimAuditDetail;
        if (active) setDetail(data);
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load audit detail."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    loadDetail();
    return () => {
      active = false;
    };
  }, [claimId]);

  const handleResume = async (decision: "approved" | "denied") => {
    if (!detail || !auditorId.trim()) return;
    setSubmitting(true);
    setError(null);

    try {
      const res = await fetch(
        `${API_BASE_URL}/api/claims/${encodeURIComponent(claimId)}/resume`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            decision,
            auditor_id: auditorId.trim(),
            version: detail.version,
          }),
        }
      );

      if (res.status === 409) {
        const conflictBody = (await res.json()) as { detail?: string };
        throw new Error(
          conflictBody.detail ||
            "Conflict (409): Another auditor already updated this claim. Refresh the page."
        );
      }
      if (!res.ok) {
        throw new Error(`Resume failed (${res.status}).`);
      }

      const updated = (await res.json()) as ClaimAuditDetail;
      setDetail(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume request failed.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
        Loading claim proof for {claimId}...
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="space-y-4">
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
          {error || `Claim '${claimId}' not found.`}
        </div>
        <Link href="/audit" className="text-xs font-medium text-cyan-700 hover:underline">
          ← Back to Audit Queue
        </Link>
      </div>
    );
  }

  const { extracted_claim: claim, payout_result: result } = detail;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            href="/audit"
            className="text-xs font-medium text-cyan-700 hover:underline"
          >
            ← Back to Audit Queue
          </Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">
            Senior Auditor Review — {detail.claim_id}
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            Provider: {claim.provider_name} · Member: {claim.patient.member_id} · Policy:{" "}
            {claim.patient.policy_id} · Version v{detail.version}
          </p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-xs font-semibold ${
            detail.paused
              ? "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
              : result.status === "approved"
                ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                : "bg-rose-50 text-rose-700 ring-1 ring-rose-200"
          }`}
        >
          {detail.paused ? "Paused for Approval" : result.status.toUpperCase()}
        </span>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-3.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left Column: Extracted CPT Bill & Deductible SQL Context */}
        <section className="space-y-5 rounded-xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)] lg:col-span-6">
          <div>
            <h2 className="text-sm font-semibold text-slate-950">
              1. Extracted Hospital Bill
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Active Policy Window: {claim.patient.policy_effective_date} to{" "}
              {claim.patient.policy_expiration_date}
            </p>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-semibold">CPT</th>
                  <th className="px-3 py-2 font-semibold">Service</th>
                  <th className="px-3 py-2 font-semibold">Date</th>
                  <th className="px-3 py-2 text-right font-semibold">Billed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {claim.line_items.map((item, idx) => (
                  <tr key={`${item.cpt_code}-${idx}`}>
                    <td className="px-3 py-2 font-mono font-semibold text-cyan-800">
                      {item.cpt_code}
                    </td>
                    <td className="px-3 py-2 text-slate-700">{item.description}</td>
                    <td className="px-3 py-2 text-slate-500">{item.service_date}</td>
                    <td className="px-3 py-2 text-right font-medium text-slate-900">
                      {formatUsd(item.billed_amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Member Deductible &amp; Limit Snapshot
            </h3>
            <div className="mt-2 grid grid-cols-3 gap-2.5 text-xs">
              <div className="rounded-lg bg-slate-50 p-2.5">
                <p className="text-slate-500">Policy Share</p>
                <p className="mt-0.5 font-semibold text-slate-900">
                  {formatUsd(detail.remaining_starting_policy_share)}
                </p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <p className="text-slate-500">Visit Fee</p>
                <p className="mt-0.5 font-semibold text-slate-900">
                  {formatUsd(detail.visit_fee)}
                </p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <p className="text-slate-500">Annual Cap</p>
                <p className="mt-0.5 font-semibold text-slate-900">
                  {detail.remaining_policy_limit !== null
                    ? formatUsd(detail.remaining_policy_limit)
                    : "None"}
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Right Column: Quoted Policy Proof, Payout Math & Approve/Deny Controls */}
        <section className="space-y-5 rounded-xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)] lg:col-span-6">
          <h2 className="text-sm font-semibold text-slate-950">
            2. Policy Proof &amp; Payout Decision
          </h2>

          <div className="grid grid-cols-3 gap-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <p className="text-[11px] text-slate-500">Total Billed</p>
              <p className="mt-1 text-sm font-semibold text-slate-900">
                {formatUsd(result.total_user_bill)}
              </p>
            </div>
            <div className="rounded-lg border border-cyan-200 bg-cyan-50/70 p-3">
              <p className="text-[11px] font-medium text-cyan-800">
                Calculated Payout
              </p>
              <p className="mt-1 text-sm font-bold text-cyan-950">
                {formatUsd(result.insurance_pay)}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <p className="text-[11px] text-slate-500">Disbursed Now</p>
              <p className="mt-1 text-sm font-semibold text-slate-900">
                {formatUsd(detail.disbursed_amount)}
              </p>
            </div>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Deterministic Rule Checks
            </h3>
            <ul className="mt-2 space-y-1 text-xs text-slate-700">
              {result.checks_done.map((check, i) => (
                <li key={i} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-600" />
                  <span>{check}</span>
                </li>
              ))}
            </ul>
          </div>

          {result.matched_policy_rules.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Quoted Policy Pages
              </h3>
              <div className="mt-2 space-y-2">
                {result.matched_policy_rules.map((rule, idx) => (
                  <div
                    key={`${rule.policy_id}-${rule.page_number}-${idx}`}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs"
                  >
                    <p className="font-semibold text-slate-800">
                      {rule.policy_id} · Page {rule.page_number} · {rule.section_title}
                    </p>
                    <p className="mt-0.5 text-slate-600">{rule.rule_text}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {detail.paused ? (
            <div className="space-y-3 border-t border-slate-100 pt-4">
              <div>
                <label
                  htmlFor="auditorId"
                  className="block text-xs font-medium text-slate-700"
                >
                  Senior Auditor ID
                </label>
                <input
                  id="auditorId"
                  type="text"
                  value={auditorId}
                  onChange={(e) => setAuditorId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-900 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
                />
              </div>
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  disabled={submitting || !auditorId.trim()}
                  onClick={() => handleResume("approved")}
                  className="flex-1 rounded-lg bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                >
                  {submitting ? "Processing..." : "Approve & Release Payout"}
                </button>
                <button
                  type="button"
                  disabled={submitting || !auditorId.trim()}
                  onClick={() => handleResume("denied")}
                  className="flex-1 rounded-lg bg-rose-600 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-rose-700 disabled:opacity-50"
                >
                  Deny Claim
                </button>
              </div>
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
              Finalized by <span className="font-semibold">{detail.auditor_id}</span> ·
              Disbursed {formatUsd(detail.disbursed_amount)}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
