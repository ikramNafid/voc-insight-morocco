import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  ChevronRight,
  Lightbulb,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  Spinner,
} from "@/components/ui";

import { get } from "@/services/api";
import type { Reco } from "@/types";
import { fmtDate } from "@/utils/format";

type Filter = "all" | "high" | "medium" | "low";

const PRIORITY: Record<
  string,
  { label: string; tone: "negative" | "warn" | "positive" }
> = {
  high: { label: "Priorité haute", tone: "negative" },
  medium: { label: "À surveiller", tone: "warn" },
  low: { label: "Point fort", tone: "positive" },
};

const KIND = {
  alert: {
    label: "Alerte",
    icon: TrendingDown,
    color: "text-rose-600",
    background: "bg-rose-50",
    border: "border-rose-200",
  },
  risk: {
    label: "Risque",
    icon: AlertTriangle,
    color: "text-amber-600",
    background: "bg-amber-50",
    border: "border-amber-200",
  },
  strength: {
    label: "Point fort",
    icon: CheckCircle2,
    color: "text-emerald-600",
    background: "bg-emerald-50",
    border: "border-emerald-200",
  },
} as const;

function Metric({
  label,
  value,
  description,
  icon: Icon,
  color,
}: {
  label: string;
  value: number;
  description: string;
  icon: typeof AlertTriangle;
  color: string;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">{label}</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-ink tabular-nums">
            {value}
          </p>
          <p className="mt-1 text-xs text-slate-400">{description}</p>
        </div>

        <div className={`rounded-xl p-3 ${color}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>
    </Card>
  );
}

function EvidenceMetric({
  label,
  value,
  color,
}: {
  label: string;
  value: string;
  color?: string;
}) {
  return (
    <div className="rounded-lg border border-slate-100 bg-white p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p
        className={`mt-1 text-xl font-semibold tabular-nums ${color || "text-ink"}`}
      >
        {value}
      </p>
    </div>
  );
}

function RecommendationCard({ reco }: { reco: Reco }) {
  const ev = reco.evidence || {};
  const kind = KIND[reco.kind as keyof typeof KIND] || KIND.risk;
  const priority = PRIORITY[reco.priority] || {
    label: reco.priority,
    tone: "warn" as const,
  };

  const Icon = kind.icon;

  const negative = Math.round((ev.negative_ratio || 0) * 100);
  const positive = Math.round((ev.positive_ratio || 0) * 100);
  const previous =
    ev.previous_negative_ratio != null
      ? Math.round(ev.previous_negative_ratio * 100)
      : null;

  return (
    <Card className="overflow-hidden transition-shadow hover:shadow-md">
      <div className="p-5 sm:p-6">
        {/* En-tête de la recommandation */}
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
          <div className="flex min-w-0 items-start gap-3">
            <div className={`rounded-xl p-3 ${kind.background}`}>
              <Icon className={`h-5 w-5 ${kind.color}`} />
            </div>

            <div className="min-w-0">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <Badge tone={priority.tone}>{priority.label}</Badge>
                <span className="text-xs text-slate-400">{kind.label}</span>
              </div>

              <h3 className="text-base font-semibold leading-snug text-ink">
                {reco.problem}
              </h3>

              <p className="mt-1 text-sm text-slate-500">
                Aspect concerné :{" "}
                <span className="font-medium text-slate-700">
                  {reco.aspect}
                </span>
              </p>
            </div>
          </div>

          <div className="shrink-0 text-xs text-slate-400 sm:text-right">
            {reco.period_start ? (
              <>
                <p className="font-medium text-slate-600">Période analysée</p>
                <p className="mt-1">
                  {fmtDate(reco.period_start)} → {fmtDate(reco.period_end)}
                </p>
              </>
            ) : (
              <p>Ensemble de l'historique</p>
            )}
          </div>
        </div>

        {/* Indicateurs */}
        <div className="mt-6">
          <div className="mb-3 flex items-center gap-2">
            <Target className="h-4 w-4 text-slate-400" />
            <h4 className="text-sm font-semibold text-slate-700">
              Indicateurs clés
            </h4>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <EvidenceMetric label="Mentions" value={String(ev.mentions ?? 0)} />

            <EvidenceMetric
              label="Avis négatifs"
              value={`${negative} %`}
              color="text-rose-600"
            />

            <EvidenceMetric
              label="Avis positifs"
              value={`${positive} %`}
              color="text-emerald-600"
            />

            <EvidenceMetric
              label="Période précédente"
              value={previous != null ? `${previous} %` : "—"}
              color="text-slate-700"
            />
          </div>

          {/* Répartition des sentiments */}
          <div className="mt-4">
            <div className="mb-2 flex justify-between text-xs text-slate-500">
              <span>Répartition des sentiments</span>
              <span>
                {negative + positive <= 100 ? 100 - negative - positive : 0}%
                neutres
              </span>
            </div>

            <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100">
              <div
                className="bg-emerald-500 transition-all"
                style={{ width: `${positive}%` }}
              />
              <div
                className="bg-slate-300 transition-all"
                style={{
                  width: `${Math.max(0, 100 - positive - negative)}%`,
                }}
              />
              <div
                className="bg-rose-500 transition-all"
                style={{ width: `${negative}%` }}
              />
            </div>

            <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-500">
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                Positifs
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-slate-300" />
                Neutres
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-rose-500" />
                Négatifs
              </span>
            </div>
          </div>

          {previous != null && (
            <div className="mt-4 flex items-center gap-2 rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-600">
              {negative > previous ? (
                <ArrowUpRight className="h-4 w-4 shrink-0 text-rose-600" />
              ) : negative < previous ? (
                <ArrowDownRight className="h-4 w-4 shrink-0 text-emerald-600" />
              ) : (
                <TrendingUp className="h-4 w-4 shrink-0 text-slate-400" />
              )}

              <span>
                Part des avis négatifs : <strong>{previous}%</strong> sur la
                période précédente, contre <strong>{negative}%</strong>{" "}
                actuellement.
              </span>
            </div>
          )}
        </div>

        {/* Action recommandée */}
        <div className="mt-5 rounded-xl border border-brand/15 bg-brand-soft/30 p-4">
          <div className="flex items-center gap-2">
            <Lightbulb className="h-4 w-4 text-brand" />
            <h4 className="text-sm font-semibold text-ink">
              Action recommandée
            </h4>
          </div>

          <p className="mt-2 text-sm leading-relaxed text-slate-700">
            {reco.action}
          </p>
        </div>
      </div>
    </Card>
  );
}

export default function Recommendations() {
  const [filter, setFilter] = useState<Filter>("all");

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["recos"],
    queryFn: () => get<Reco[]>("/recommendations"),
  });

  const recommendations = data || [];

  const counts = useMemo(
    () => ({
      all: recommendations.length,
      high: recommendations.filter((r) => r.priority === "high").length,
      medium: recommendations.filter((r) => r.priority === "medium").length,
      low: recommendations.filter((r) => r.priority === "low").length,
    }),
    [recommendations],
  );

  const filtered = useMemo(
    () =>
      recommendations.filter((r) => filter === "all" || r.priority === filter),
    [recommendations, filter],
  );

  if (isLoading) {
    return (
      <>
        <PageHeader
          title="Recommandations"
          desc="Des pistes d'action fondées sur les retours de vos clients."
        />
        <div className="space-y-4">
          <Spinner />
        </div>
      </>
    );
  }

  if (isError) {
    return (
      <>
        <PageHeader
          title="Recommandations"
          desc="Des pistes d'action fondées sur les retours de vos clients."
        />
        <Card className="p-6 text-center">
          <AlertTriangle className="mx-auto h-8 w-8 text-rose-500" />
          <p className="mt-3 font-medium text-ink">
            Impossible de charger les recommandations.
          </p>
          <Button className="mt-4" onClick={() => refetch()}>
            Réessayer
          </Button>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Recommandations"
        desc="Identifiez les points à améliorer et les forces de votre entreprise à partir des avis clients."
      />

      {/* Introduction */}
      <div className="mb-6 flex items-start gap-3 rounded-xl border border-brand/15 bg-brand-soft/30 p-4">
        <div className="rounded-lg bg-white p-2 text-brand shadow-sm">
          <Sparkles className="h-5 w-5" />
        </div>
        <div>
          <p className="text-sm font-semibold text-ink">
            Des données aux actions concrètes
          </p>
          <p className="mt-1 text-sm leading-relaxed text-slate-600">
            Ces recommandations s'appuient sur les tendances et les sentiments
            détectés dans vos avis. Chaque proposition présente les indicateurs
            qui permettent de la justifier.
          </p>
        </div>
      </div>

      {/* Indicateurs globaux */}
      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric
          label="Recommandations"
          value={counts.all}
          description="Au total"
          icon={Lightbulb}
          color="bg-brand-soft text-brand"
        />

        <Metric
          label="Priorité haute"
          value={counts.high}
          description="À traiter en premier"
          icon={ShieldAlert}
          color="bg-rose-50 text-rose-600"
        />

        <Metric
          label="À surveiller"
          value={counts.medium}
          description="Points de vigilance"
          icon={AlertTriangle}
          color="bg-amber-50 text-amber-600"
        />

        <Metric
          label="Points forts"
          value={counts.low}
          description="À préserver et valoriser"
          icon={CheckCircle2}
          color="bg-emerald-50 text-emerald-600"
        />
      </div>

      {/* Liste et filtres */}
      <div className="mb-4 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="font-semibold text-ink">Vos recommandations</h2>
          <p className="mt-1 text-xs text-slate-500">
            {filtered.length} résultat(s)
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {(
            [
              ["all", "Toutes"],
              ["high", "Priorité haute"],
              ["medium", "À surveiller"],
              ["low", "Points forts"],
            ] as [Filter, string][]
          ).map(([value, label]) => (
            <Button
              key={value}
              size="sm"
              variant={filter === value ? "default" : "outline"}
              onClick={() => setFilter(value)}
            >
              {label}
              <span className="ml-1 opacity-70">{counts[value]}</span>
            </Button>
          ))}
        </div>
      </div>

      {!recommendations.length ? (
        <Card className="p-6">
          <EmptyState
            title="Aucune recommandation pour le moment"
            desc="Les recommandations apparaîtront lorsque suffisamment d'avis auront été analysés. Continuez à importer vos données pour enrichir votre analyse."
          />
        </Card>
      ) : !filtered.length ? (
        <Card className="p-6">
          <EmptyState
            title="Aucun résultat dans cette catégorie"
            desc="Aucune recommandation ne correspond au filtre sélectionné."
          />
          <div className="mt-3 text-center">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setFilter("all")}
            >
              Voir toutes les recommandations
            </Button>
          </div>
        </Card>
      ) : (
        <div className="space-y-4">
          {filtered.map((reco) => (
            <RecommendationCard key={reco.id} reco={reco} />
          ))}
        </div>
      )}

      <p className="mt-5 text-center text-xs text-slate-400">
        Les recommandations sont générées à partir des données disponibles dans
        votre espace entreprise.
      </p>
    </>
  );
}
