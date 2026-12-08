"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV_ITEMS, type NavIconName } from "@/lib/nav";

function NavIcon({ name }: { name: NavIconName }) {
  switch (name) {
    case "claim":
      return (
        <svg className="h-[18px] w-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
          <path d="M9 12h6m-6 4h4m2 5H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5.586a1 1 0 0 1 .707.293l5.414 5.414a1 1 0 0 1 .293.707V19a2 2 0 0 1-2 2Z" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case "audit":
      return (
        <svg className="h-[18px] w-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
          <path d="M9 12.75 11.25 15 15 9.75M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case "policies":
      return (
        <svg className="h-[18px] w-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
          <path d="M12 6.042A8.967 8.967 0 0 0 6 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 0 1 6 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 0 1 6-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0 0 18 18a8.967 8.967 0 0 0-6 2.292m0-14.25v14.25" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
  }
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <div className="flex h-full flex-col justify-between px-3 py-5">
      <div className="space-y-6">
        <Link
          href="/submit"
          onClick={onNavigate}
          className="flex items-center gap-2.5 px-2.5 text-slate-950"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-950 text-xs font-bold tracking-tight text-white">
            CC
          </span>
          <span className="text-[15px] font-semibold tracking-tight">ClearClaim</span>
        </Link>

        <nav aria-label="Main navigation">
          <ul className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const isActive =
                pathname === item.href || pathname.startsWith(`${item.href}/`);

              return (
                <li key={item.id}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    className={`group flex items-center justify-between rounded-lg px-2.5 py-2 text-[13.5px] transition-all ${
                      isActive
                        ? "bg-slate-900 font-medium text-white shadow-xs"
                        : "font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <span
                        className={
                          isActive
                            ? "text-cyan-400"
                            : "text-slate-400 transition-colors group-hover:text-slate-700"
                        }
                      >
                        <NavIcon name={item.icon} />
                      </span>
                      <span className="truncate">{item.label}</span>
                    </span>

                    {typeof item.count === "number" ? (
                      <span
                        className={`rounded-md px-1.5 py-0.5 text-[11px] font-semibold tabular-nums ${
                          isActive
                            ? "bg-white/15 text-white"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {item.count}
                      </span>
                    ) : null}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </div>

      <div className="flex items-center gap-2.5 rounded-lg border border-slate-200/80 bg-slate-50/80 px-2.5 py-2">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-cyan-600 text-[11px] font-semibold text-white">
          AJ
        </span>
        <div className="min-w-0">
          <p className="truncate text-xs font-medium text-slate-900">Adjuster Desk</p>
          <p className="truncate text-[11px] text-slate-500">Auto-limit $2,500</p>
        </div>
      </div>
    </div>
  );
}

export function Sidebar() {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <>
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-slate-950 text-[10px] font-bold text-white">
            CC
          </span>
          <span className="text-sm font-semibold text-slate-950">ClearClaim</span>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-expanded={mobileOpen}
          aria-label="Toggle navigation"
          className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          {mobileOpen ? "Close" : "Menu"}
        </button>
      </header>

      {mobileOpen ? (
        <div className="border-b border-slate-200 bg-white md:hidden">
          <SidebarContent onNavigate={() => setMobileOpen(false)} />
        </div>
      ) : null}

      <aside className="hidden md:sticky md:top-0 md:block md:h-screen md:w-1/5 md:min-w-[210px] md:max-w-[260px] md:shrink-0 md:border-r md:border-slate-200/80 md:bg-white">
        <SidebarContent />
      </aside>
    </>
  );
}
