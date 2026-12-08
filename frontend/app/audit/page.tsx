export default function AuditQueuePage() {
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
    </div>
  );
}
