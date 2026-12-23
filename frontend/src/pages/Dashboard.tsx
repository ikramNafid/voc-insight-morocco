import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CalendarClock,
  CheckCheck,
  Layers,
  MessageSquare,
  Minus,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  BarList,
  DistBar,
  ScoreGauge,
  Segmented,
  SENT,
  Skeleton,
} from "@/components/dashboard/widgets";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
} from "@/components/ui";
import { RANGES, useRange } from "@/hooks/useRange";
import { get } from "@/services/api";
import type {
  Alert,
  AspectEvo,
  AspectRow,
  Kpis,
  Topic,
  TrendPoint,
} from "@/types";
import { LANG_LABEL, SOURCE_LABEL } from "@/utils/format";

const tip = {
  contentStyle: {
    borderRadius: 10,
    border: "1px solid #e2e8f0",
    fontSize: 12,
    boxShadow: "0 8px 24px -12px rgba(21,24,58,.25)",
  },
};

const nf = (n: number) => n.toLocaleString("fr-FR");

const fmtTick = (d: string, gran: string) => {
  const dt = new Date(d + "T00:00:00");

  return gran === "month"
    ? dt.toLocaleDateString("fr-FR", {
        month: "short",
        year: "2-digit",
      })
    : dt.toLocaleDateString("fr-FR", {
        day: "2-digit",
        month: "short",
      });
};

function KpiMini({
  icon: I,
  label,
  value,
  sub,
}: {
  icon: typeof Layers;
  label: string;
  value: React.ReactNode;
  sub?: string;
}) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-slate-100 bg-slate-50/60 p-4">
      <span className="rounded-md bg-white p-2 text-brand shadow-sm">
        <I className="h-4 w-4" />
      </span>

      <div className="min-w-0">
        <p className="text-xs text-slate-500">{label}</p>
        <p className="font-display text-2xl font-semibold leading-tight tabular-nums text-ink">
          {value}
        </p>
        {sub && <p className="text-xs text-slate-400">{sub}</p>}
      </div>
    </div>
  );
}

function SentimentLine({
  color,
  label,
  value,
  total,
}: {
  color: string;
  label: string;
  value: number;
  total: number;
}) {
  return (
    <li className="flex items-center justify-between gap-3 text-sm">
      <span className="flex items-center gap-2 text-slate-600">
        <span
          className="h-2.5 w-2.5 rounded-full"
          style={{ background: color }}
        />
        {label}
      </span>

      <span className="tabular-nums">
        <b className="text-ink">{nf(value)}</b>{" "}
        <span className="text-xs text-slate-400">
          {total ? Math.round((value / total) * 100) : 0} %
        </span>
      </span>
    </li>
  );
}

export default function Dashboard() {
  const { range, setRange, params } = useRange();

  const [gran, setGran] = useState<"day" | "week" | "month">("week");

  const k = useQuery({
    queryKey: ["kpis", params],
    queryFn: () => get<Kpis>("/dashboard/kpis", params),
  });

  const trends = useQuery({
    queryKey: ["trends", gran, params],
    queryFn: () =>
      get<TrendPoint[]>("/dashboard/trends", {
        granularity: gran,
        ...params,
      }),
  });

  const aspects = useQuery({
    queryKey: ["aspects", params],
    queryFn: () => get<AspectRow[]>("/dashboard/aspects", params),
  });

  const evo = useQuery({
    queryKey: ["evo", params],
    queryFn: () => get<AspectEvo[]>("/dashboard/aspects/evolution", params),
  });

  const langs = useQuery({
    queryKey: ["langs", params],
    queryFn: () =>
      get<{ language: string; count: number }[]>(
        "/dashboard/languages",
        params,
      ),
  });

  const srcs = useQuery({
    queryKey: ["srcs", params],
    queryFn: () =>
      get<{ source: string; count: number }[]>("/dashboard/sources", params),
  });

  const alerts = useQuery({
    queryKey: ["alerts"],
    queryFn: () => get<Alert[]>("/dashboard/alerts"),
  });

  const topics = useQuery({
    queryKey: ["topics"],
    queryFn: () => get<Topic[]>("/dashboard/topics"),
  });

  const header = (
    <PageHeader
      title="Vue d'ensemble"
      desc="Suivez la satisfaction et les tendances de vos clients."
      actions={
        <Segmented
          label="Période"
          value={range}
          onChange={setRange}
          options={RANGES.map((r) => ({
            v: r.v,
            l: r.s,
          }))}
        />
      }
    />
  );

  // Chargement des indicateurs principaux
  if (k.isLoading) {
    return (
      <>
        {header}

        <div className="grid gap-5 lg:grid-cols-3">
          <Skeleton className="h-64 lg:col-span-1" />
          <Skeleton className="h-64 lg:col-span-2" />
        </div>

        <div className="mt-5 grid gap-5 lg:grid-cols-2">
          <Skeleton className="h-72" />
          <Skeleton className="h-72" />
        </div>
      </>
    );
  }

  const kp = k.data!;

  // Aucun avis disponible
  if (!kp.total) {
    return (
      <>
        {header}

        <Card>
          <EmptyState
            title="Aucun avis pour le moment"
            desc="Importez vos premiers avis clients pour découvrir les tendances, les sentiments et les thématiques."
            action={
              <Button asChild>
                <Link to="/app/data-sources">
                  <Upload className="h-4 w-4" />
                  Importer des données
                </Link>
              </Button>
            }
          />
        </Card>
      </>
    );
  }

  const evoMap = new Map((evo.data || []).map((e) => [e.aspect, e]));

  const asp = aspects.data || [];
  const series = trends.data || [];
  const enough = series.length >= 3;

  const totalA = kp.positive + kp.neutral + kp.negative;

  const donut = [
    {
      key: "positive",
      name: "Positif",
      value: kp.positive,
    },
    {
      key: "neutral",
      name: "Neutre",
      value: kp.neutral,
    },
    {
      key: "negative",
      name: "Négatif",
      value: kp.negative,
    },
  ];

  return (
    <>
      {header}

      {/* Alertes */}
      {!!alerts.data?.length && (
        <div className="mb-5 space-y-2">
          {alerts.data.map((a, i) => (
            <div
              key={i}
              className="flex items-start gap-3 rounded-xl border border-warn/30 bg-warn-soft px-4 py-3 text-sm"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />

              <div>
                <p className="font-medium text-slate-800">{a.message}</p>

                <p className="text-xs text-slate-500">
                  Analyse statistique · {a.evidence.recent_n} avis récents
                  contre {a.evidence.baseline_n} avis de référence
                </p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Satisfaction globale et indicateurs clés */}
      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <CardHeader
            title="Satisfaction globale"
            desc={`Sur ${nf(totalA)} avis analysés`}
          />

          <div className="space-y-5 px-5 py-5">
            <ScoreGauge score={kp.satisfaction_score} />

            <div className="space-y-2">
              <DistBar pos={kp.positive} neu={kp.neutral} neg={kp.negative} />

              <ul className="space-y-1.5">
                <SentimentLine
                  color={SENT.positive}
                  label="Positifs"
                  value={kp.positive}
                  total={totalA}
                />

                <SentimentLine
                  color={SENT.neutral}
                  label="Neutres"
                  value={kp.neutral}
                  total={totalA}
                />

                <SentimentLine
                  color={SENT.negative}
                  label="Négatifs"
                  value={kp.negative}
                  total={totalA}
                />
              </ul>
            </div>
          </div>
        </Card>

        <div className="space-y-5 lg:col-span-8">
          {/* KPI */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <KpiMini
              icon={MessageSquare}
              label="Avis clients"
              value={nf(kp.total)}
            />

            <KpiMini
              icon={CheckCheck}
              label="Avis analysés"
              value={nf(kp.analyzed)}
              sub={`${Math.round((kp.analyzed / kp.total) * 100)} % du total`}
            />

            <KpiMini
              icon={CalendarClock}
              label="Nouveaux avis (7 j)"
              value={nf(kp.new_feedbacks)}
            />

            <KpiMini
              icon={Layers}
              label="Aspects identifiés"
              value={kp.aspects_identified}
            />
          </div>

          {/* Évolution des avis */}
          <Card>
            <CardHeader
              title="Évolution des avis"
              desc="Volume des avis et répartition des sentiments par période"
              action={
                <Segmented
                  label="Granularité"
                  value={gran}
                  onChange={setGran}
                  options={[
                    { v: "day", l: "Jour" },
                    { v: "week", l: "Semaine" },
                    { v: "month", l: "Mois" },
                  ]}
                />
              }
            />

            <div className="h-64 px-2 pb-3 pt-4">
              {!series.length ? (
                <EmptyState title="Pas encore de données" />
              ) : enough ? (
                <ResponsiveContainer>
                  <AreaChart data={series} margin={{ left: -10, right: 12 }}>
                    <defs>
                      {(["positive", "negative", "neutral"] as const).map(
                        (s) => (
                          <linearGradient
                            key={s}
                            id={`g-${s}`}
                            x1="0"
                            y1="0"
                            x2="0"
                            y2="1"
                          >
                            <stop
                              offset="0%"
                              stopColor={SENT[s]}
                              stopOpacity={0.28}
                            />
                            <stop
                              offset="100%"
                              stopColor={SENT[s]}
                              stopOpacity={0}
                            />
                          </linearGradient>
                        ),
                      )}
                    </defs>

                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#eef0f5"
                      vertical={false}
                    />

                    <XAxis
                      dataKey="date"
                      tick={{ fontSize: 11 }}
                      tickFormatter={(d) => fmtTick(d, gran)}
                      tickLine={false}
                      axisLine={false}
                    />

                    <YAxis
                      tick={{ fontSize: 11 }}
                      allowDecimals={false}
                      tickLine={false}
                      axisLine={false}
                    />

                    <Tooltip
                      {...tip}
                      labelFormatter={(d) => fmtTick(String(d), gran)}
                    />

                    <Legend iconType="circle" />

                    <Area
                      type="monotone"
                      dataKey="neutral"
                      name="Neutre"
                      stroke={SENT.neutral}
                      fill="url(#g-neutral)"
                      strokeWidth={2}
                    />

                    <Area
                      type="monotone"
                      dataKey="positive"
                      name="Positif"
                      stroke={SENT.positive}
                      fill="url(#g-positive)"
                      strokeWidth={2}
                    />

                    <Area
                      type="monotone"
                      dataKey="negative"
                      name="Négatif"
                      stroke={SENT.negative}
                      fill="url(#g-negative)"
                      strokeWidth={2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex h-full flex-col">
                  <ResponsiveContainer>
                    <BarChart data={series} margin={{ left: -10, right: 12 }}>
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="#eef0f5"
                        vertical={false}
                      />

                      <XAxis
                        dataKey="date"
                        tick={{ fontSize: 11 }}
                        tickFormatter={(d) => fmtTick(d, gran)}
                        tickLine={false}
                        axisLine={false}
                      />

                      <YAxis
                        tick={{ fontSize: 11 }}
                        allowDecimals={false}
                        tickLine={false}
                        axisLine={false}
                      />

                      <Tooltip {...tip} />
                      <Legend iconType="circle" />

                      <Bar
                        dataKey="positive"
                        name="Positif"
                        fill={SENT.positive}
                        radius={[4, 4, 0, 0]}
                      />

                      <Bar
                        dataKey="neutral"
                        name="Neutre"
                        fill={SENT.neutral}
                        radius={[4, 4, 0, 0]}
                      />

                      <Bar
                        dataKey="negative"
                        name="Négatif"
                        fill={SENT.negative}
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {!!series.length && !enough && (
              <p className="border-t border-slate-100 bg-slate-50/60 px-5 py-2.5 text-xs text-slate-500">
                Vos avis couvrent{" "}
                {series.length === 1
                  ? "une seule période"
                  : "seulement deux périodes"}
                . Pour suivre une évolution, importez un fichier avec une
                colonne <b>date</b> (sans date, le jour d'import est utilisé).
              </p>
            )}
          </Card>
        </div>
      </div>

      {/* Analyse des aspects */}
      <Card className="mt-5">
        <CardHeader
          title="Analyse des aspects"
          desc="Nombre de mentions, répartition des sentiments et évolution des tendances"
        />

        {!asp.length ? (
          <EmptyState
            title="Aucun aspect identifié"
            desc="Les aspects apparaissent après l'analyse des avis clients."
          />
        ) : (
          <div className="overflow-x-auto">
            <div className="min-w-[640px] divide-y divide-slate-100">
              <div className="grid grid-cols-[1.3fr_0.6fr_2fr_0.6fr_0.9fr] gap-4 bg-slate-50/70 px-5 py-2.5 text-xs font-semibold text-slate-500">
                <span>Aspect</span>
                <span>Mentions</span>
                <span>Répartition des sentiments</span>
                <span>Score</span>
                <span>Tendance</span>
              </div>

              {asp.map((a) => {
                const e = evoMap.get(a.aspect);
                const sc = a.score;

                const tone =
                  sc == null
                    ? "gray"
                    : sc >= 60
                      ? "positive"
                      : sc >= 45
                        ? "warn"
                        : "negative";

                return (
                  <div
                    key={a.aspect}
                    className="grid grid-cols-[1.3fr_0.6fr_2fr_0.6fr_0.9fr] items-center gap-4 px-5 py-3.5 text-sm"
                  >
                    <span className="font-medium text-slate-800">
                      {a.aspect}
                    </span>

                    <span className="tabular-nums text-slate-600">
                      {nf(a.mentions)}
                    </span>

                    <div>
                      <DistBar
                        pos={a.positive}
                        neu={a.neutral}
                        neg={a.negative}
                      />

                      <p className="mt-1 text-[11px] text-slate-400">
                        {nf(a.positive)} positifs · {nf(a.neutral)} neutres ·{" "}
                        {nf(a.negative)} négatifs
                      </p>
                    </div>

                    <span>
                      <Badge tone={tone} className="tabular-nums">
                        {sc ?? "—"}
                      </Badge>
                    </span>

                    <span>
                      {!e || e.trend === "insufficient_data" ? (
                        <span
                          className="text-xs text-slate-400"
                          title="Pas assez de mentions sur chaque moitié de période"
                        >
                          Données insuffisantes
                        </span>
                      ) : e.trend === "improving" ? (
                        <Badge tone="positive">
                          <ArrowUpRight className="h-3 w-3" />+{e.delta}
                        </Badge>
                      ) : e.trend === "declining" ? (
                        <Badge tone="negative">
                          <ArrowDownRight className="h-3 w-3" />
                          {e.delta}
                        </Badge>
                      ) : (
                        <Badge>
                          <Minus className="h-3 w-3" />
                          Stable
                        </Badge>
                      )}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </Card>

      {/* Répartitions */}
      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Répartition des avis" />

          <div className="relative h-56 p-2">
            <ResponsiveContainer>
              <PieChart>
                <Pie
                  data={donut}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={62}
                  outerRadius={88}
                  paddingAngle={2}
                  stroke="none"
                >
                  {donut.map((d) => (
                    <Cell key={d.key} fill={SENT[d.key as keyof typeof SENT]} />
                  ))}
                </Pie>

                <Tooltip {...tip} />
              </PieChart>
            </ResponsiveContainer>

            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="font-display text-3xl font-semibold text-ink">
                {nf(totalA)}
              </span>

              <span className="text-xs text-slate-400">avis analysés</span>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="Répartition par langue" />

          <BarList
            items={(langs.data || []).map((l) => ({
              label: LANG_LABEL[l.language] || l.language,
              count: l.count,
            }))}
          />
        </Card>

        <Card>
          <CardHeader title="Répartition par source" />

          <BarList
            color="#15183A"
            items={(srcs.data || []).map((s) => ({
              label: SOURCE_LABEL[s.source] || s.source,
              count: s.count,
            }))}
          />
        </Card>
      </div>

      {/* Thématiques récurrentes */}
      {!!topics.data?.length && (
        <Card className="mt-5">
          <CardHeader
            title="Thématiques récurrentes"
            desc="Principaux sujets identifiés automatiquement dans les avis clients"
          />

          <ul className="grid gap-px bg-slate-100 sm:grid-cols-2 lg:grid-cols-3">
            {topics.data.slice(0, 6).map((t) => (
              <li key={t.id} className="bg-white px-5 py-3.5">
                <p className="truncate font-medium text-slate-800" dir="auto">
                  {t.label}
                </p>

                <div className="mt-1.5 flex items-center gap-2 text-xs text-slate-500">
                  <span>{nf(t.size)} avis</span>

                  {t.negative_ratio != null && (
                    <Badge
                      tone={
                        t.negative_ratio >= 0.5
                          ? "negative"
                          : t.negative_ratio >= 0.3
                            ? "warn"
                            : "positive"
                      }
                    >
                      {Math.round(t.negative_ratio * 100)} % négatifs
                    </Badge>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
