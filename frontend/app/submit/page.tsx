export default function SubmitClaimPage() {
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
          <form className="space-y-4">
            <div>
              <label htmlFor="memberId" className="block text-xs font-medium text-slate-700">
                Member ID
              </label>
              <input
                id="memberId"
                type="text"
                placeholder="Enter member ID"
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
              />
            </div>

            <div>
              <label htmlFor="policySelect" className="block text-xs font-medium text-slate-700">
                Policy Plan
              </label>
              <select
                id="policySelect"
                defaultValue=""
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
              >
                <option value="" disabled>
                  Select a policy rulebook
                </option>
              </select>
            </div>

            <div>
              <label htmlFor="claimNotes" className="block text-xs font-medium text-slate-700">
                Bill Summary or Notes
              </label>
              <textarea
                id="claimNotes"
                rows={4}
                placeholder="Paste billed items, visit date, or attach the hospital bill PDF..."
                className="mt-1.5 w-full resize-none rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-cyan-600 focus:outline-none focus:ring-2 focus:ring-cyan-500/15"
              />
            </div>

            <div>
              <label
                htmlFor="billFile"
                className="flex cursor-pointer items-center justify-between rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs text-slate-600 transition hover:border-slate-300 hover:bg-slate-100/70"
              >
                <span className="font-medium text-slate-700">Attach hospital bill (PDF)</span>
                <span className="rounded-md bg-white px-2 py-1 font-medium text-slate-700 shadow-2xs ring-1 ring-slate-200/80">
                  Browse
                </span>
                <input id="billFile" type="file" accept=".pdf" className="sr-only" />
              </label>
            </div>

            <button
              type="button"
              className="w-full rounded-lg bg-slate-950 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-900/20"
            >
              Run Adjudication
            </button>
          </form>
        </section>

        <section className="flex flex-col justify-between rounded-xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)] lg:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <h2 className="text-sm font-semibold text-slate-950">Decision Output</h2>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
              Idle
            </span>
          </div>

          <div className="flex flex-1 flex-col items-center justify-center py-16 text-center">
            <div className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-400">
              <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M9 12h6m-6 4h4m2 5H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5.586a1 1 0 0 1 .707.293l5.414 5.414a1 1 0 0 1 .293.707V19a2 2 0 0 1-2 2Z" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>
            <p className="mt-3 text-sm font-medium text-slate-800">No active claim</p>
            <p className="mt-1 max-w-xs text-xs text-slate-500">
              Submit a bill on the left to stream extracted items, policy citations, and payout math.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
