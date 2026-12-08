export default function PoliciesPage() {
  return (
    <div>
      <div className="mb-7 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">
            Rulebooks
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Upload insurance policy PDFs to index billing tables and coverage exclusions.
          </p>
        </div>
        <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-lg bg-slate-950 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-slate-800">
          <span>Upload PDF</span>
          <input type="file" accept=".pdf" className="sr-only" />
        </label>
      </div>

      <div className="rounded-xl border border-slate-200/90 bg-white px-6 py-16 text-center shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
        <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-400">
          <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
            <path d="M12 6.042A8.967 8.967 0 0 0 6 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 0 1 6 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 0 1 6-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0 0 18 18a8.967 8.967 0 0 0-6 2.292m0-14.25v14.25" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
        <p className="mt-3 text-sm font-medium text-slate-800">No rulebooks uploaded</p>
        <p className="mt-1 text-xs text-slate-500">
          Upload a policy PDF to index its coverage rules and fee schedules.
        </p>
      </div>
    </div>
  );
}
