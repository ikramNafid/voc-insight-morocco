import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Clock3,
  FileSpreadsheet,
  Lightbulb,
  RefreshCw,
} from "lucide-react";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Spinner,
  statusTone,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { get } from "@/services/api";
import type { AspectRow, ImportJob, Kpis, Reco, TrendPoint } from "@/types";
import { fmtDate, fmtDateTime } from "@/utils/format";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

interface Run {
  id: number;
  status: string;
  total: number;
  analyzed: number;
  failed: number;
  started_at: string;
  finished_at: string | null;
  model_versions: Record<string, string> | null;
  error: string | null;
}

interface Cmp {
  a: { kpis: Kpis; aspects: AspectRow[] };
  b: { kpis: Kpis; aspects: AspectRow[] };
}

const STATUS_LABELS: Record<string, string> = {
  completed: "Terminée",
  running: "En cours",
  failed: "Échec",
  pending: "En attente",
  processing: "En traitement",
};

function ErrorMessage({
  message = "Une erreur est survenue lors du chargement des données.",
  onRetry,
}: {
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-red-100 bg-red-50 p-6 text-center">
      <AlertTriangle className="h-6 w-6 text-red-500" />
      <p className="text-sm text-red-700">{message}</p>
      {onRetry && (
        <Button variant="outline" onClick={onRetry}>
          <RefreshCw className="mr-2 h-4 w-4" />
          Réessayer
        </Button>
      )}
    </div>
  );
}

function StatCard({
  title,
  value,
  description,
  icon: Icon,
}: {
  title: string;
  value: string | number;
  description: string;
  icon: React.ElementType;
}) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">{title}</p>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">
            {value}
          </p>
          <p className="mt-1 text-xs text-slate-400">{description}</p>
        </div>
        <div className="rounded-xl bg-slate-100 p-3">
          <Icon className="h-5 w-5 text-slate-600" />
        </div>
      </div>
    </Card>
  );
}

export default function HistoryPage() {
  const runs = useQuery({
    queryKey: ["runs"],
    queryFn: () => get<Run[]>("/history"),
  });

  const imports = useQuery({
    queryKey: ["imports"],
    queryFn: () => get<ImportJob[]>("/import/history"),
  });

  const recos = useQuery({
    queryKey: ["recos-hist"],
    queryFn: () => get<Reco[]>("/recommendations", { history: true }),
  });

  const trends = useQuery({
    queryKey: ["trends", "day", {}],
    queryFn: () =>
      get<TrendPoint[]>("/dashboard/trends", { granularity: "day" }),
  });

  const [periods, setPeriods] = useState({
    as: "",
    ae: "",
    bs: "",
    be: "",
  });

  const [compareEnabled, setCompareEnabled] = useState(false);

  const comparison = useQuery({
    queryKey: ["cmp", periods],
    enabled: compareEnabled,
    queryFn: () =>
      get<Cmp>("/dashboard/compare", {
        a_start: `${periods.as}T00:00:00Z`,
        a_end: `${periods.ae}T23:59:59Z`,
        b_start: `${periods.bs}T00:00:00Z`,
        b_end: `${periods.be}T23:59:59Z`,
      }),
  });

  const peaks = useMemo(() => {
    const values = trends.data || [];

    if (values.length < 5) return [];

    const mean =
      values.reduce((sum, item) => sum + item.negative, 0) / values.length;

    const standardDeviation = Math.sqrt(
      values.reduce((sum, item) => sum + (item.negative - mean) ** 2, 0) /
        values.length,
    );

    if (!standardDeviation) return [];

    return values
      .filter((item) => (item.negative - mean) / standardDeviation >= 2)
      .slice(-5);
  }, [trends.data]);

  const comparisonReady =
    periods.as &&
    periods.ae &&
    periods.bs &&
    periods.be &&
    periods.as <= periods.ae &&
    periods.bs <= periods.be;

  const updatePeriod = (key: keyof typeof periods, value: string) => {
    setPeriods((previous) => ({
      ...previous,
      [key]: value,
    }));
    setCompareEnabled(false);
  };

  const negativePercentage = (kpis?: Kpis) =>
    kpis?.analyzed
      ? `${Math.round((kpis.negative / kpis.analyzed) * 100)} %`
      : "—";

  const comparisonAspects = useMemo(() => {
    if (!comparison.data) return [];

    const aspects = new Set([
      ...comparison.data.a.aspects.map((item) => item.aspect),
      ...comparison.data.b.aspects.map((item) => item.aspect),
    ]);

    return Array.from(aspects).map((name) => ({
      name,
      A:
        comparison.data!.a.aspects.find((item) => item.aspect === name)
          ?.score ?? 0,
      B:
        comparison.data!.b.aspects.find((item) => item.aspect === name)
          ?.score ?? 0,
    }));
  }, [comparison.data]);

  const totalAnalyzed = (runs.data || []).reduce(
    (sum, run) => sum + run.analyzed,
    0,
  );

  const completedRuns = (runs.data || []).filter(
    (run) => run.status === "completed",
  ).length;

  const totalImports = imports.data?.length || 0;
  const totalRecommendations = recos.data?.length || 0;

  return (
    <>
      <PageHeader
        title="Historique des activités"
        desc="Retrouvez vos analyses, vos importations et l'évolution de vos résultats."
      />

      {/* Indicateurs globaux */}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Analyses exécutées"
          value={runs.data?.length ?? "—"}
          description={`${completedRuns} analyses terminées`}
          icon={Activity}
        />
        <StatCard
          title="Avis analysés"
          value={runs.data ? totalAnalyzed.toLocaleString("fr-FR") : "—"}
          description="Total des analyses enregistrées"
          icon={CheckCircle2}
        />
        <StatCard
          title="Importations"
          value={imports.data ? totalImports : "—"}
          description="Fichiers importés"
          icon={FileSpreadsheet}
        />
        <StatCard
          title="Recommandations"
          value={recos.data ? totalRecommendations : "—"}
          description="Recommandations enregistrées"
          icon={Lightbulb}
        />
      </div>

      {/* Comparaison de périodes */}
      <Card className="mb-6 overflow-hidden">
        <CardHeader
          title="Comparer deux périodes"
          desc="Analysez l'évolution des indicateurs et des aspects entre deux intervalles de dates."
        />

        <div className="space-y-5 p-5">
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 p-4">
              <div className="mb-4 flex items-center gap-2">
                <div className="rounded-lg bg-indigo-50 p-2">
                  <CalendarDays className="h-4 w-4 text-indigo-600" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink">Période A</p>
                  <p className="text-xs text-slate-400">
                    Première période de référence
                  </p>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Date de début">
                  <Input
                    type="date"
                    value={periods.as}
                    onChange={(event) => updatePeriod("as", event.target.value)}
                  />
                </Field>
                <Field label="Date de fin">
                  <Input
                    type="date"
                    value={periods.ae}
                    min={periods.as || undefined}
                    onChange={(event) => updatePeriod("ae", event.target.value)}
                  />
                </Field>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 p-4">
              <div className="mb-4 flex items-center gap-2">
                <div className="rounded-lg bg-violet-50 p-2">
                  <CalendarDays className="h-4 w-4 text-violet-600" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink">Période B</p>
                  <p className="text-xs text-slate-400">
                    Deuxième période à comparer
                  </p>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Date de début">
                  <Input
                    type="date"
                    value={periods.bs}
                    onChange={(event) => updatePeriod("bs", event.target.value)}
                  />
                </Field>
                <Field label="Date de fin">
                  <Input
                    type="date"
                    value={periods.be}
                    min={periods.bs || undefined}
                    onChange={(event) => updatePeriod("be", event.target.value)}
                  />
                </Field>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">
              Sélectionnez les quatre dates pour lancer la comparaison.
            </p>
            <Button
              disabled={!comparisonReady || comparison.isFetching}
              onClick={() => setCompareEnabled(true)}
            >
              {comparison.isFetching ? (
                <Spinner />
              ) : (
                <Activity className="mr-2 h-4 w-4" />
              )}
              Comparer les périodes
            </Button>
          </div>

          {comparison.isError && (
            <ErrorMessage
              message="Impossible de comparer ces périodes. Vérifiez les dates et réessayez."
              onRetry={() => comparison.refetch()}
            />
          )}

          {comparison.isFetching && <Spinner />}

          {comparison.data && !comparison.isFetching && (
            <div className="space-y-5 border-t border-slate-100 pt-5">
              <h3 className="font-semibold text-ink">
                Résultats de la comparaison
              </h3>

              <div className="overflow-x-auto">
                <Table>
                  <thead>
                    <tr>
                      <Th>Indicateur</Th>
                      <Th>Période A</Th>
                      <Th>Période B</Th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <Td>Avis analysés</Td>
                      <Td>{comparison.data.a.kpis.analyzed}</Td>
                      <Td>{comparison.data.b.kpis.analyzed}</Td>
                    </tr>
                    <tr>
                      <Td>Score de satisfaction</Td>
                      <Td>
                        {comparison.data.a.kpis.satisfaction_score ?? "—"}
                      </Td>
                      <Td>
                        {comparison.data.b.kpis.satisfaction_score ?? "—"}
                      </Td>
                    </tr>
                    <tr>
                      <Td>Part des avis négatifs</Td>
                      <Td>{negativePercentage(comparison.data.a.kpis)}</Td>
                      <Td>{negativePercentage(comparison.data.b.kpis)}</Td>
                    </tr>
                  </tbody>
                </Table>
              </div>

              {comparisonAspects.length > 0 && (
                <div>
                  <h4 className="mb-3 text-sm font-semibold text-ink">
                    Comparaison des scores par aspect
                  </h4>
                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={comparisonAspects}
                        margin={{
                          top: 10,
                          right: 10,
                          left: 0,
                          bottom: 35,
                        }}
                      >
                        <CartesianGrid
                          strokeDasharray="3 3"
                          stroke="#eef0f5"
                          vertical={false}
                        />
                        <XAxis
                          dataKey="name"
                          tick={{ fontSize: 11 }}
                          angle={-20}
                          textAnchor="end"
                          interval={0}
                        />
                        <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Legend />
                        <Bar
                          dataKey="A"
                          name="Période A"
                          fill="#6366f1"
                          radius={[4, 4, 0, 0]}
                        />
                        <Bar
                          dataKey="B"
                          name="Période B"
                          fill="#0f766e"
                          radius={[4, 4, 0, 0]}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="mt-2 text-center text-xs text-slate-400">
                    Score par aspect sur une échelle de 0 à 100.
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      </Card>

      {/* Événements et recommandations */}
      <div className="mb-6 grid gap-5 xl:grid-cols-2">
        <Card className="overflow-hidden">
          <CardHeader
            title="Pics d'avis négatifs"
            desc="Jours où le volume d'avis négatifs dépasse significativement la tendance habituelle."
          />

          {trends.isLoading ? (
            <div className="p-6">
              <Spinner />
            </div>
          ) : trends.isError ? (
            <div className="p-4">
              <ErrorMessage
                message="Impossible de charger les tendances."
                onRetry={() => trends.refetch()}
              />
            </div>
          ) : peaks.length === 0 ? (
            <EmptyState
              title="Aucun pic détecté"
              desc="Aucun jour ne présente actuellement de hausse statistiquement inhabituelle."
            />
          ) : (
            <ul className="divide-y divide-slate-100">
              {peaks.map((item) => (
                <li
                  key={item.date}
                  className="flex items-center justify-between gap-3 px-5 py-4"
                >
                  <div className="flex items-center gap-3">
                    <div className="rounded-lg bg-red-50 p-2">
                      <AlertTriangle className="h-4 w-4 text-red-500" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-ink">
                        {fmtDate(item.date)}
                      </p>
                      <p className="text-xs text-slate-400">
                        Hausse inhabituelle
                      </p>
                    </div>
                  </div>
                  <Badge tone="negative">{item.negative} avis négatifs</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="overflow-hidden">
          <CardHeader
            title="Historique des recommandations"
            desc="Les dernières recommandations générées à partir de vos analyses."
          />

          {recos.isLoading ? (
            <div className="p-6">
              <Spinner />
            </div>
          ) : recos.isError ? (
            <div className="p-4">
              <ErrorMessage
                message="Impossible de charger les recommandations."
                onRetry={() => recos.refetch()}
              />
            </div>
          ) : !recos.data?.length ? (
            <EmptyState
              title="Aucune recommandation"
              desc="Les recommandations apparaîtront ici lorsque vos analyses auront identifié des points à améliorer."
            />
          ) : (
            <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
              {recos.data.map((recommendation) => (
                <li key={recommendation.id} className="px-5 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className="rounded-lg bg-amber-50 p-2">
                        <Lightbulb className="h-4 w-4 text-amber-600" />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-ink">
                          {recommendation.problem}
                        </p>
                        <p className="mt-1 text-xs text-slate-400">
                          {fmtDateTime(recommendation.created_at)}
                        </p>
                      </div>
                    </div>
                    <Badge
                      tone={
                        recommendation.priority === "high"
                          ? "negative"
                          : recommendation.priority === "medium"
                            ? "warn"
                            : "positive"
                      }
                    >
                      {recommendation.priority === "high"
                        ? "Haute"
                        : recommendation.priority === "medium"
                          ? "Moyenne"
                          : "Faible"}
                    </Badge>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Historique des analyses */}
      <Card className="mb-6 overflow-hidden">
        <CardHeader
          title="Analyses exécutées"
          desc="Suivez les traitements effectués et les versions des modèles utilisés."
        />

        {runs.isLoading ? (
          <div className="p-6">
            <Spinner />
          </div>
        ) : runs.isError ? (
          <div className="p-4">
            <ErrorMessage
              message="Impossible de charger l'historique des analyses."
              onRetry={() => runs.refetch()}
            />
          </div>
        ) : !runs.data?.length ? (
          <EmptyState
            title="Aucune analyse enregistrée"
            desc="Les traitements apparaîtront ici après leur exécution."
          />
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr>
                  <Th>#</Th>
                  <Th>Date de lancement</Th>
                  <Th>Statut</Th>
                  <Th>Avis analysés</Th>
                  <Th>Échecs</Th>
                  <Th>Modèles utilisés</Th>
                </tr>
              </thead>
              <tbody>
                {runs.data.map((run) => (
                  <tr key={run.id}>
                    <Td>
                      <span className="font-medium text-ink">#{run.id}</span>
                    </Td>
                    <Td>
                      <div className="flex items-center gap-2 whitespace-nowrap">
                        <Clock3 className="h-3.5 w-3.5 text-slate-400" />
                        {fmtDateTime(run.started_at)}
                      </div>
                    </Td>
                    <Td>
                      <Badge tone={statusTone(run.status)}>
                        {STATUS_LABELS[run.status] || run.status}
                      </Badge>
                    </Td>
                    <Td>
                      {run.analyzed} / {run.total}
                    </Td>
                    <Td>
                      {run.failed > 0 ? (
                        <span className="font-medium text-red-600">
                          {run.failed}
                        </span>
                      ) : (
                        <span className="text-slate-500">0</span>
                      )}
                    </Td>
                    <Td>
                      <div className="space-y-1 text-xs text-slate-500">
                        {run.model_versions
                          ? Object.entries(run.model_versions)
                              .filter(([key]) => key !== "topic_modeling")
                              .map(([key, value]) => (
                                <div key={key}>
                                  <span className="font-medium text-slate-600">
                                    {key} :
                                  </span>{" "}
                                  {value}
                                </div>
                              ))
                          : "Non renseigné"}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </Card>

      {/* Historique des imports */}
      <Card className="overflow-hidden">
        <CardHeader
          title="Historique des importations"
          desc="Retrouvez les derniers fichiers ajoutés à votre espace."
        />

        {imports.isLoading ? (
          <div className="p-6">
            <Spinner />
          </div>
        ) : imports.isError ? (
          <div className="p-4">
            <ErrorMessage
              message="Impossible de charger l'historique des importations."
              onRetry={() => imports.refetch()}
            />
          </div>
        ) : !imports.data?.length ? (
          <EmptyState
            title="Aucune importation"
            desc="Les fichiers importés apparaîtront ici."
          />
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr>
                  <Th>Fichier</Th>
                  <Th>Date d'importation</Th>
                  <Th>Avis importés</Th>
                  <Th>Statut</Th>
                </tr>
              </thead>
              <tbody>
                {imports.data.slice(0, 10).map((job) => (
                  <tr key={job.id}>
                    <Td>
                      <div className="flex items-center gap-2">
                        <FileSpreadsheet className="h-4 w-4 text-slate-400" />
                        <span className="font-medium text-ink">
                          {job.filename}
                        </span>
                      </div>
                    </Td>
                    <Td className="whitespace-nowrap">
                      {fmtDateTime(job.created_at)}
                    </Td>
                    <Td>{job.imported}</Td>
                    <Td>
                      <Badge tone={statusTone(job.status)}>
                        {STATUS_LABELS[job.status] || job.status}
                      </Badge>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </Card>
    </>
  );
}
