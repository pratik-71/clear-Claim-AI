import type { Metadata } from "next";
import { Sidebar } from "@/components/Sidebar";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClearClaim AI",
  description: "Enterprise Claims Adjudication Platform",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#f8fafc] text-slate-900">
        <div className="flex min-h-screen w-full flex-col md:flex-row">
          <Sidebar />
          <main className="min-w-0 flex-1 md:w-4/5">
            <div className="mx-auto w-full max-w-6xl px-5 py-7 md:px-10 md:py-8">
              {children}
            </div>
          </main>
        </div>
      </body>
    </html>
  );
}
