import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Clock3, Download, Loader2, MapPin } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, PageHeader, Spinner, statusTone } from "@/components/ui";
import { get, post } from "@/services/api";
import type { ImportJob } from "@/types";
import { errMsg } from "@/utils/format";

interface Conn {
  kind: string;
  status: string;
  credentials_configured: boolean;
}

interface GoogleMapsImportResponse {
  job: Pick<ImportJob, "id" | "status" | "total_rows" | "imported" | "duplicates"> & { report?: Record<string, string> };
}

const IMPORT_STATUS: Record<string, string> = {
  pending: "Demande en attente",
  processing: "Import en cours",
  completed: "Import terminé",
  failed: "Import non terminé",
};
const MAX_GOOGLE_MAPS_REVIEWS = 99_999;

export default function Connectors() {
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [maxReviews, setMaxReviews] = useState(MAX_GOOGLE_MAPS_REVIEWS);
  const [jobId, setJobId] = useState<number | null>(null);
  const { data, isLoading } = useQuery({
    queryKey: ["connectors"],
    queryFn: () => get<Conn[]>("/connectors"),
  });
  const googleMaps = data?.find((connector) => connector.kind === "google_maps");
  const importMutation = useMutation({
    mutationFn: () => {
      const params = new URLSearchParams({ url: url.trim(), max_reviews: String(maxReviews) });
      return post<GoogleMapsImportResponse>(`/import/google-maps?${params.toString()}`, {});
    },
    onSuccess: ({ job }) => {
      setJobId(job.id);
      queryClient.invalidateQueries({ queryKey: ["imports"] });
    },
  });
  const importQuery = useQuery({
    queryKey: ["google-maps-import", jobId],
    enabled: jobId !== null,
    queryFn: () => get<ImportJob>(`/import/${jobId}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ["completed", "failed"].includes(status) ? false : 1500;
    },
  });
  const job = importQuery.data;
  const isConfigured = Boolean(googleMaps?.credentials_configured);
  const isJobActive = Boolean(job && ["pending", "processing"].includes(job.status));

  useEffect(() => {
    if (job && ["completed", "failed"].includes(job.status)) {
      queryClient.invalidateQueries({ queryKey: ["imports"] });
    }
  }, [job, queryClient]);

  if (isLoading) return <Spinner />;

  return (
    <>
      <PageHeader
        title="Sources de données"
        desc="Importez les avis Google Maps d'un établissement via Apify."
      />
      {!googleMaps ? (
        <Card className="rounded-2xl p-6 text-sm text-slate-600">
          Le service d'import n'est pas disponible actuellement. Réessayez plus tard.
        </Card>
      ) : (
        <Card className="overflow-hidden rounded-2xl border-slate-200 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 bg-gradient-to-r from-brand-soft/60 via-white to-white px-5 py-5 sm:px-7">
            <div className="flex items-center gap-4">
              <div className="rounded-xl bg-white p-3 text-brand shadow-sm ring-1 ring-slate-200/70">
                <MapPin className="h-6 w-6" aria-hidden="true" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-ink">Google Maps</h2>
                <p className="mt-0.5 text-sm text-slate-500">Avis de votre établissement</p>
              </div>
            </div>
            <Badge tone={isConfigured ? "positive" : "gray"} className="gap-1.5 px-3 py-1.5 text-sm">
              <span className={`h-2 w-2 rounded-full ${isConfigured ? "bg-pos" : "bg-slate-400"}`} aria-hidden="true" />
              {isConfigured ? "Prêt pour l'import" : "Indisponible actuellement"}
            </Badge>
          </div>

          <div className="space-y-6 px-5 py-6 sm:px-7 sm:py-7">
            <p className="max-w-2xl text-sm leading-6 text-slate-600">
              {isConfigured
                ? "Le service d'import est disponible. Vous pouvez importer les avis de votre établissement."
                : "Le service d'import n'est pas disponible actuellement. Réessayez plus tard."}
            </p>

            {isConfigured && (
              <form className="space-y-5" onSubmit={(event) => { event.preventDefault(); setJobId(null); importMutation.mutate(); }}>
                <Field label="Lien Google Maps de votre établissement" hint="Collez le lien de la fiche Google Maps à importer.">
                  <Input
                    type="url"
                    required
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    placeholder="https://www.google.com/maps/place/Nom-de-l'établissement"
                    className="h-11 rounded-lg"
                    disabled={importMutation.isPending || isJobActive}
                  />
                </Field>
                <Field label="Nombre maximal d'avis" hint={`Choisissez entre 1 et ${MAX_GOOGLE_MAPS_REVIEWS.toLocaleString("fr-FR")} avis.`}>
                  <Input
                    type="number"
                    min={1}
                    max={MAX_GOOGLE_MAPS_REVIEWS}
                    required
                    value={maxReviews}
                    onChange={(event) => setMaxReviews(Number(event.target.value))}
                    className="h-11 rounded-lg sm:max-w-xs"
                    disabled={importMutation.isPending || isJobActive}
                  />
                </Field>
                <div className="flex gap-3 rounded-xl border border-amber-200/80 bg-amber-50/70 p-4 text-sm leading-5 text-amber-950/80">
                  <Clock3 className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
                  <p>
                    Un import complet peut prendre du temps et consommer des crédits Apify. Le nombre demandé est un plafond, pas une garantie de récupérer tous les avis disponibles.
                  </p>
                </div>
                {importMutation.isError && <ErrorBox message={errMsg(importMutation.error)} />}
                <Button
                  type="submit"
                  size="lg"
                  loading={importMutation.isPending}
                  disabled={!url.trim() || maxReviews < 1 || maxReviews > MAX_GOOGLE_MAPS_REVIEWS || importMutation.isPending || isJobActive}
                  className="rounded-lg px-5 shadow-sm"
                >
                  {!importMutation.isPending && <Download className="h-4 w-4" aria-hidden="true" />}
                  Importer les avis
                </Button>
              </form>
            )}

            {jobId !== null && importQuery.isLoading && (
              <div className="flex items-center gap-3 rounded-xl border border-brand/15 bg-brand-soft/40 p-4 text-sm text-brand-dark" role="status" aria-live="polite">
                <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                Préparation du suivi de votre import…
              </div>
            )}
            {importQuery.isError && <ErrorBox message={errMsg(importQuery.error)} />}

            {job && (
              <div
                className={`rounded-xl border p-5 ${job.status === "completed" ? "border-pos/20 bg-pos-soft/40" : job.status === "failed" ? "border-neg/20 bg-neg-soft/40" : "border-brand/15 bg-brand-soft/40"}`}
                aria-live="polite"
                role={isJobActive ? "status" : undefined}
              >
                <div className="flex items-start gap-3">
                  {job.status === "completed" ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-pos" aria-hidden="true" />
                  ) : job.status === "failed" ? (
                    <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-neg" aria-hidden="true" />
                  ) : (
                    <Loader2 className="mt-0.5 h-5 w-5 shrink-0 animate-spin text-brand" aria-hidden="true" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-ink">{IMPORT_STATUS[job.status] || "Mise à jour de l'import"}</p>
                    {job.status === "completed" && (
                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        <div className="rounded-lg border border-white/70 bg-white/80 p-4">
                          <p className="text-2xl font-semibold tabular-nums text-pos">{job.imported}</p>
                          <p className="mt-1 text-sm text-slate-600">Nouveaux avis importés</p>
                        </div>
                        <div className="rounded-lg border border-white/70 bg-white/80 p-4">
                          <p className="text-2xl font-semibold tabular-nums text-slate-700">{job.duplicates}</p>
                          <p className="mt-1 text-sm text-slate-600">Doublons ignorés</p>
                        </div>
                      </div>
                    )}
                    {job.status === "failed" && <p className="mt-1 text-sm text-neg">L'import n'a pas pu aboutir.</p>}
                    {job.report?.error && job.status === "failed" && <div className="mt-3"><ErrorBox message={job.report.error} /></div>}
                    {job.report?.analysis_error && <div className="mt-3"><ErrorBox message={`Les avis sont importés, mais leur analyse n'a pas abouti : ${job.report.analysis_error}`} /></div>}
                  </div>
                </div>
              </div>
            )}

          </div>
        </Card>
      )}
    </>
  );
}
