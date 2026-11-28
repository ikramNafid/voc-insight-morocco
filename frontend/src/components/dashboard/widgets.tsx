import { cn } from "@/utils/cn";

export const SENT = { positive: "#16946B", negative: "#D43F5A", neutral: "#9AA3B5" } as const;

/** Jauge semi-circulaire 0–100. Le score = 50 + 50 × (positifs − négatifs) / analysés. */
export function ScoreGauge({ score }: { score: number | null }) {
  const v = score == null ? 0 : Math.max(0, Math.min(100, score));
  const color = score == null ? "#cbd5e1" : v >= 60 ? SENT.positive : v >= 45 ? "#C97A0B" : SENT.negative;
  const label = score == null ? "Pas de données" : v >= 70 ? "Très positive" : v >= 60 ? "Plutôt positive" : v >= 45 ? "Mitigée" : "À surveiller";
  return (
    <div className="flex flex-col items-center" title="Score = 50 + 50 × (positifs − négatifs) / feedbacks analysés">
      <svg viewBox="0 0 220 125" className="w-full max-w-[260px]" role="img" aria-label={`Score de satisfaction ${score ?? "indisponible"} sur 100`}>
        <path d="M 20 110 A 90 90 0 0 1 200 110" fill="none" stroke="#E7EAF2" strokeWidth="16" strokeLinecap="round" pathLength={100} />
        <path d="M 20 110 A 90 90 0 0 1 200 110" fill="none" stroke={color} strokeWidth="16" strokeLinecap="round" pathLength={100} strokeDasharray={`${v} 100`} style={{ transition: "stroke-dasharray .6s ease" }} />
        <text x="110" y="92" textAnchor="middle" className="fill-ink" style={{ font: "600 44px 'Bricolage Grotesque Variable', sans-serif" }}>{score == null ? "—" : Math.round(v)}</text>
        <text x="110" y="113" textAnchor="middle" className="fill-slate-400" style={{ font: "400 11px 'IBM Plex Sans', sans-serif" }}>sur 100</text>
      </svg>
      <span className="mt-1 rounded-full px-3 py-1 text-xs font-medium" style={{ background: `${color}1A`, color }}>{label}</span>
    </div>
  );
}

/** Barre empilée positif / neutre / négatif (largeurs proportionnelles). */
export function DistBar({ pos, neu, neg, className }: { pos: number; neu: number; neg: number; className?: string }) {
  const t = pos + neu + neg;
  if (!t) return <div className={cn("h-2.5 rounded-full bg-slate-100", className)} />;
  return (
    <div className={cn("flex h-2.5 overflow-hidden rounded-full bg-slate-100", className)} role="img" aria-label={`${pos} positifs, ${neu} neutres, ${neg} négatifs`}>
      <div style={{ width: `${(pos / t) * 100}%`, background: SENT.positive }} />
      <div style={{ width: `${(neu / t) * 100}%`, background: SENT.neutral }} />
      <div style={{ width: `${(neg / t) * 100}%`, background: SENT.negative }} />
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-slate-200/70", className)} />;
}

export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { v: T; l: string }[]; label: string }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 shadow-[0_1px_2px_rgba(21,24,58,.04)]">
      {options.map((o) => (
        <button key={o.v} onClick={() => onChange(o.v)} aria-pressed={value === o.v}
          className={cn("rounded-md px-3 py-1.5 text-xs font-medium transition-colors", value === o.v ? "bg-ink text-white" : "text-slate-600 hover:bg-slate-100")}>{o.l}</button>
      ))}
    </div>
  );
}

/** Liste de barres horizontales (langues, sources). */
export function BarList({ items, color = "#3846D4" }: { items: { label: string; count: number }[]; color?: string }) {
  const total = items.reduce((s, i) => s + i.count, 0);
  const max = Math.max(1, ...items.map((i) => i.count));
  if (!items.length) return <p className="px-5 py-8 text-center text-sm text-slate-500">Aucune donnée</p>;
  return (
    <ul className="space-y-3 px-5 py-4">
      {[...items].sort((a, b) => b.count - a.count).map((i) => (
        <li key={i.label}>
          <div className="mb-1 flex items-baseline justify-between text-sm"><span className="text-slate-700">{i.label}</span><span className="tabular-nums text-slate-500">{i.count} <span className="text-xs text-slate-400">· {total ? Math.round((i.count / total) * 100) : 0} %</span></span></div>
          <div className="h-2 rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ width: `${(i.count / max) * 100}%`, background: color }} /></div>
        </li>
      ))}
    </ul>
  );
}
