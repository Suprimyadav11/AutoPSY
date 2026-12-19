import { CheckCircle2, ClipboardCheck, Search, ShieldCheck } from "lucide-react";

const ITEMS = [
  { icon: Search, title: "Search", text: "Across all files" },
  { icon: ShieldCheck, title: "Verify", text: "SHA-256 hashes" },
  { icon: ClipboardCheck, title: "Analyze", text: "Find patterns" },
  { icon: CheckCircle2, title: "Decide", text: "You're in control" },
];

export default function ClosingPanel({ className = "" }) {
  return (
    <section
      className={`card overflow-hidden px-6 py-10 text-center sm:px-10 sm:py-12 ${className}`}
      aria-label="AutoPSY principles"
    >
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-teal-50 text-teal-700 border border-teal-100">
        <ShieldCheck className="h-6 w-6" aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-2xl font-semibold tracking-tight text-slate-900">
        Focused. Evidence-based. Reliable.
      </h2>
      <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-500">
        AutoPSY helps you find the truth in your digital evidence — with proof, sources and your judgment.
      </p>

      <div className="mx-auto mt-8 grid max-w-3xl grid-cols-2 gap-6 sm:grid-cols-4 sm:gap-4">
        {ITEMS.map(({ icon: Icon, title, text }) => (
          <div key={title} className="flex flex-col items-center">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-50 text-slate-600 border border-slate-200/80">
              <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <p className="mt-2.5 text-sm font-semibold text-slate-800">{title}</p>
            <p className="mt-0.5 text-xs text-slate-500">{text}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
