import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, TrendingDown } from "lucide-react";
import { Badge, Card, EmptyState, PageHeader, Spinner } from "@/components/ui";
import { get } from "@/services/api";
import type { Reco } from "@/types";
import { fmtDate } from "@/utils/format";

const PRIO: Record<string, { l: string; t: string }> = { high: { l: "Priorité haute", t: "negative" }, medium: { l: "Priorité moyenne", t: "warn" }, low: { l: "À valoriser", t: "positive" } };
const KIND_ICON = { alert: TrendingDown, risk: AlertTriangle, strength: CheckCircle2 } as const;

export default function Recommendations() {
  const { data, isLoading } = useQuery({ queryKey: ["recos"], queryFn: () => get<Reco[]>("/recommendations") });
  if (isLoading) return <Spinner />;
  return (
    <>
      <PageHeader title="Recommendations & Insights" desc="Générées uniquement à partir de vos analyses : chaque recommandation affiche les chiffres qui la justifient." />
      {!data?.length ? <Card><EmptyState title="Aucune recommandation pour le moment" desc="Elles apparaissent lorsqu'au moins 5 mentions d'un même aspect ont été analysées." /></Card> : (
        <div className="space-y-4">{data.map((r) => {
          const I = KIND_ICON[r.kind as keyof typeof KIND_ICON] || AlertTriangle;
          const ev = r.evidence || {};
          return (
            <Card key={r.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-start gap-3"><I className={`mt-0.5 h-5 w-5 ${r.kind === "strength" ? "text-pos" : r.kind === "alert" ? "text-neg" : "text-warn"}`} /><div><p className="font-semibold text-ink">{r.problem}</p><p className="mt-0.5 text-xs text-slate-500">Aspect : {r.aspect} · {r.period_start ? `Période : ${fmtDate(r.period_start)} → ${fmtDate(r.period_end)}` : "Période : tout l'historique"}</p></div></div>
                <Badge tone={PRIO[r.priority]?.t}>{PRIO[r.priority]?.l}</Badge>
              </div>
              <div className="mt-4 grid gap-4 md:grid-cols-[1fr_1.4fr]">
                <div className="rounded-lg bg-slate-50 p-3 text-sm"><p className="mb-1 text-xs font-medium text-slate-500">Indicateurs justificatifs</p>
                  <ul className="space-y-0.5 text-slate-700"><li>Mentions : <b>{ev.mentions}</b></li><li>Part de négatifs : <b>{Math.round((ev.negative_ratio || 0) * 100)} %</b></li><li>Part de positifs : <b>{Math.round((ev.positive_ratio || 0) * 100)} %</b></li>
                    {ev.previous_negative_ratio != null && <li>Période précédente : <b>{Math.round(ev.previous_negative_ratio * 100)} %</b> de négatifs</li>}</ul></div>
                <div className="text-sm"><p className="mb-1 text-xs font-medium text-slate-500">Action recommandée</p><p className="text-slate-700">{r.action}</p></div>
              </div>
            </Card>
          );
        })}</div>
      )}
    </>
  );
}
