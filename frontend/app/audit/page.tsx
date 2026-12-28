"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ClaimPayoutResult } from "@/schemas/claim";

interface AuditQueueItem {
  claim_id: string;
  version: number;
  paused: boolean;
  disbursed_amount: string | number;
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

export default function AuditQueuePage() {
  const [items, setItems] = useState<AuditQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadQueue() {
      try {
        const res = await fetch(`${API_BASE_URL}/api/claims/audit`);
        if (!res.ok) {
          throw new Error(`Failed to load audit queue (${res.status}).`);
        }
        const data = (await res.json()) as AuditQueueItem[];
        if (active) setItems(data);
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Unable to load audit queue."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    loadQueue();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div>
      <div className="mb-7">
        <h1 className="text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">
          Audit Queue
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Claims paused for senior review before payout is released.
        </p>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200/90 bg-white px-6 py-14 text-center text-sm text-slate-500">
          Loading audit queue...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200/90 bg-white px-6 py-16 text-center shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-400">
            <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
              <path d="M9 12.75 11.25 15 15 9.75M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <p className="mt-3 text-sm font-medium text-slate-800">Audit queue is empty</p>
          <p className="mt-1 text-xs text-slate-500">
            Flagged claims and payouts over $2,500 will appear here for approval.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Link
              key={item.claim_id}
              href={`/audit/${encodeURIComponent(item.claim_id)}`}
              className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200/90 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition hover:border-cyan-300"
            >
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="text-sm font-semibold text-slate-950">
                    {item.claim_id}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                      item.paused
                        ? "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
                        : "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                    }`}
                  >
                    {item.paused ? "Paused for Review" : item.payout_result.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  Version v{item.version} · Total Bill{" "}
                  {formatUsd(item.payout_result.total_user_bill)}
                </p>
              </div>
              <div className="text-right">
                <p className="text-xs text-slate-500">Proposed Payout</p>
                <p className="text-sm font-bold text-cyan-900">
                  {formatUsd(item.payout_result.insurance_pay)}
                </p>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
