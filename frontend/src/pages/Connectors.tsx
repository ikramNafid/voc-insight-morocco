import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, CheckCircle2, CircleAlert, Clock3, Link2, Loader2, MapPin, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { Button, Card, ErrorBox, Field, Input, Spinner } from "@/components/ui";
import { get, post, put } from "@/services/api";
import type { ImportJob } from "@/types";

const GENERIC_ERROR = "Impossible de récupérer vos avis. Veuillez réessayer.";

function logRequestFailure(operation: string, error: unknown) {
  const failure = error as {
    code?: string;
    message?: string;
    response?: { status?: number; data?: { detail?: unknown } };
  };
  // Log only response diagnostics; never log Axios config or authorization headers.
  console.error(`[VoC Insight] ${operation} failed`, {
    status: failure.response?.status,
    code: failure.code,
    message: failure.message,
    detail: failure.response?.data?.detail,
  });
}

interface GoogleMapsSyncState {
  url: string;
  enabled: boolean;
  frequency_days: number;
  last_run_at: string | null;
  next_run_at: string | null;
  status: "disabled" | "queued" | "running" | "completed" | "failed";
  active_job_id: number | null;
  retry_job_id?: number | null;
  run_uncertain?: boolean;
  last_error?: string | null;
}

interface GoogleMapsImportResponse {
  job: Pick<ImportJob, "id" | "status">;
}

function formatDate(value: string | null, enabled: boolean) {
  if (!value) return enabled ? "À venir" : "—";
  return new Date(value).toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export default function Connectors() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [jobId, setJobId] = useState<number | null>(null);
  const urlEdited = useRef(false);

  const syncQuery = useQuery({
    queryKey: ["google-maps-sync"],
    queryFn: () => get<GoogleMapsSyncState | null>("/google-maps-sync"),
    refetchInterval: (query) => {
      const sync = query.state.data;
      return sync?.active_job_id || ["queued", "running"].includes(sync?.status || "") ? 2000 : 30000;
    },
  });
  const recentImports = useQuery({ queryKey: ["imports"], queryFn: () => get<ImportJob[]>("/import/history") });

  useEffect(() => {
    if (syncQuery.data && !urlEdited.current) setUrl(syncQuery.data.url || "");
    if (syncQuery.data?.active_job_id) setJobId(syncQuery.data.active_job_id);
  }, [syncQuery.data]);

  const importMutation = useMutation({
    mutationFn: () => {
      const params = new URLSearchParams({
        url: url.trim(),
      });
      return post<GoogleMapsImportResponse>(`/import/google-maps?${params.toString()}`, {});
    },
    onSuccess: ({ job }) => {
      setJobId(job.id);
      void queryClient.invalidateQueries({ queryKey: ["google-maps-sync"] });
      void queryClient.invalidateQueries({ queryKey: ["imports"] });
    },
    onError: (error) => logRequestFailure("Google Maps import", error),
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

  const syncMutation = useMutation({
    mutationFn: (enabled: boolean) => put<GoogleMapsSyncState>("/google-maps-sync", {
      url: url.trim() || syncQuery.data?.url,
      enabled,
    }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["google-maps-sync"] });
    },
    onError: (error) => logRequestFailure("Google Maps synchronization update", error),
  });

  const retryMutation = useMutation({
    mutationFn: (retryJobId: number) => post<ImportJob>(`/import/${retryJobId}/retry`, {}),
    onSuccess: (retriedJob) => {
      setJobId(retriedJob.id);
      void queryClient.invalidateQueries({ queryKey: ["google-maps-sync"] });
    },
    onError: (error) => logRequestFailure("Google Maps import retry", error),
  });

  const job = importQuery.data;
  const isJobActive = Boolean(job && ["pending", "processing"].includes(job.status));
  const canManageSync = user?.role === "admin" || user?.role === "owner";
  const canToggle = canManageSync && syncQuery.isSuccess && Boolean(syncQuery.data?.url) && !syncMutation.isPending;
  const enabled = syncQuery.data?.enabled ?? false;
  const syncFailed = syncQuery.data?.status === "failed" || Boolean(syncQuery.data?.last_error);

  useEffect(() => {
    if (job && ["completed", "failed"].includes(job.status)) {
      void queryClient.invalidateQueries({ queryKey: ["imports"] });
      void queryClient.invalidateQueries({ queryKey: ["google-maps-sync"] });
    }
  }, [job, queryClient]);

  if (syncQuery.isLoading) return <Spinner />;

  const jobMessage = job?.status === "failed"
    ? GENERIC_ERROR
    : job?.status === "completed"
      ? (syncQuery.data?.last_run_at ? "Vos avis sont actualisés." : "Vos avis ont été importés avec succès.")
      : job && isJobActive
        ? "Vos avis sont en cours d'importation."
        : null;

  return (
    <main className="mx-auto grid w-full max-w-5xl gap-6 px-1 pb-8 sm:gap-7 sm:px-2 lg:gap-8">
      <header className="relative overflow-hidden rounded-2xl border border-brand/10 bg-brand-soft px-6 py-7 text-ink shadow-sm sm:px-9 sm:py-8 lg:px-10">
        <div className="pointer-events-none absolute -right-12 -top-24 h-64 w-64 rounded-full border border-white/10" aria-hidden="true" />
        <div className="pointer-events-none absolute -right-1 -top-10 h-44 w-44 rounded-full border border-cyan-200/10" aria-hidden="true" />
        <div className="relative max-w-2xl">
          
          <h1 className="font-display text-3xl font-semibold tracking-tight sm:text-4xl">Vos sources de données</h1>
          <p className="mt-3 max-w-xl text-sm leading-6 text-slate-600 sm:text-base sm:leading-7">
            Connectez votre établissement et retrouvez ses avis dans votre espace, avec leur actualisation automatique si vous le souhaitez.
          </p>
        </div>
      </header>

      <Card className="group overflow-hidden rounded-[1.6rem] border border-slate-200/80 bg-white shadow-[0_14px_42px_rgba(15,23,42,.055)] transition-shadow duration-300 hover:shadow-[0_20px_54px_rgba(15,23,42,.085)]">
        <section aria-labelledby="connect-google-maps-title">
          <div className="flex flex-col gap-5 border-b border-slate-100 px-5 py-6 sm:flex-row sm:items-center sm:px-8 sm:py-7 lg:px-9">
            <div className="flex min-w-0 flex-1 items-start gap-4">
              <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-brand-soft text-brand ring-1 ring-brand/10" aria-hidden="true">
                <MapPin className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                  <h2 id="connect-google-maps-title" className="font-display text-xl font-semibold tracking-tight text-ink sm:text-2xl">Connectez votre établissement</h2>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-brand/15 bg-brand-soft px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-brand-dark">
                    <span className="h-1.5 w-1.5 rounded-full bg-brand" aria-hidden="true" />
                    Google Maps
                  </span>
                </div>
                <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">Importez les avis de votre établissement pour mieux comprendre vos clients.</p>
              </div>
            </div>
            <div className="hidden h-12 w-12 shrink-0 place-items-center rounded-2xl bg-slate-50 text-slate-300 ring-1 ring-slate-100 sm:grid" aria-hidden="true">
              <Link2 className="h-5 w-5" />
            </div>
          </div>

          <div className="px-5 py-6 sm:px-8 sm:py-7 lg:px-9">
            <form className="space-y-5" onSubmit={(event) => {
              event.preventDefault();
              setJobId(null);
              importMutation.mutate();
            }}>
              <Field label="Lien Google Maps">
                <div className="group/input relative mt-1">
                  <Link2 className="pointer-events-none absolute left-4 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-slate-400 transition-colors group-focus-within/input:text-brand" aria-hidden="true" />
                  <Input
                    required
                    type="url"
                    value={url}
                    onChange={(event) => {
                      urlEdited.current = true;
                      setUrl(event.target.value);
                    }}
                    placeholder="Collez le lien Google Maps de votre établissement"
                    className="h-[3.1rem] rounded-xl border-slate-200 bg-white pl-12 pr-4 text-sm text-slate-800 transition placeholder:text-slate-400 hover:border-slate-300 focus:border-brand focus:ring-4 focus:ring-brand/10 disabled:bg-slate-100 sm:text-sm"
                    disabled={importMutation.isPending || isJobActive}
                  />
                </div>
              </Field>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                <Button
                  type="submit"
                  size="lg"
                  loading={importMutation.isPending}
                  disabled={!url.trim() || importMutation.isPending || isJobActive}
                  className="h-11 w-full rounded-xl bg-brand px-6 text-sm font-semibold shadow-sm transition hover:-translate-y-0.5 hover:bg-brand-dark sm:w-auto sm:min-w-52"
                >
                  Importer mes avis
                </Button>
               
              </div>
            </form>

            {importMutation.isError && <div className="mt-5"><ErrorBox message={GENERIC_ERROR} /></div>}
            {importQuery.isError && <div className="mt-5"><ErrorBox message={GENERIC_ERROR} /></div>}
            {jobMessage && (
              <div className={`mt-5 flex items-start gap-3 rounded-2xl border px-4 py-3.5 text-sm leading-5 ${job?.status === "failed" ? "border-red-200 bg-red-50 text-red-800" : "border-brand/15 bg-brand-soft/70 text-brand-dark"}`} role="status" aria-live="polite">
                <span className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full ${job?.status === "failed" ? "bg-red-100" : "bg-white/80"}`}>
                  {job?.status === "failed" ? <CircleAlert className="h-4 w-4" aria-hidden="true" /> : isJobActive ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                </span>
                <span className="pt-0.5 font-medium">{jobMessage}</span>
              </div>
            )}
          </div>
        </section>
      </Card>

      <Card className="overflow-hidden rounded-[1.6rem] border border-slate-200/80 bg-white shadow-[0_14px_42px_rgba(15,23,42,.055)]">
        <section aria-labelledby="automatic-refresh-title">
          <div className="flex flex-col gap-5 px-5 py-6 sm:px-8 sm:py-7 lg:flex-row lg:items-start lg:justify-between lg:px-9">
            <div className="flex items-start gap-4">
              <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-brand-soft text-brand ring-1 ring-brand/10" aria-hidden="true">
                <CalendarDays className="h-5 w-5" />
              </div>
              <div className="max-w-2xl">
                <h2 id="automatic-refresh-title" className="font-display text-xl font-semibold tracking-tight text-[#172344] sm:text-2xl">Actualisation automatique</h2>
                <p className="mt-2 text-sm leading-6 text-slate-500">Activez cette option et nous récupérerons automatiquement vos nouveaux avis chaque semaine. Vous n'aurez plus besoin d'intervenir.</p>
              </div>
            </div>

            <div className={`inline-flex w-fit items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold ${syncFailed ? "border-red-200 bg-red-50 text-red-700" : syncQuery.data?.status === "running" || syncQuery.data?.status === "queued" ? "border-indigo-200 bg-indigo-50 text-indigo-700" : enabled ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-slate-200 bg-slate-50 text-slate-500"}`}>
              <span className={`h-2 w-2 rounded-full ${syncFailed ? "bg-red-500" : syncQuery.data?.status === "running" || syncQuery.data?.status === "queued" ? "animate-pulse bg-indigo-500" : enabled ? "bg-emerald-500" : "bg-slate-400"}`} aria-hidden="true" />
              {syncQuery.data?.status === "running" || syncQuery.data?.status === "queued"
                ? "Actualisation en cours"
                : syncFailed
                  ? "Dernière actualisation échouée"
                  : enabled ? "Actualisation activée" : "Désactivée"}
            </div>
          </div>

          <div className="mx-5 rounded-2xl border border-slate-200/80 bg-slate-50/70 p-4 sm:mx-8 sm:p-5 lg:mx-9">
            <input
              id="weekly-refresh"
              role="switch"
              type="checkbox"
              checked={enabled}
              disabled={!canToggle}
              onChange={(event) => syncMutation.mutate(event.target.checked)}
              className="peer sr-only"
            />
            <label htmlFor="weekly-refresh" className={`flex items-center justify-between gap-5 rounded-xl outline-none transition-shadow peer-focus-visible:ring-4 peer-focus-visible:ring-cyan-500/20 ${canToggle ? "cursor-pointer" : "cursor-not-allowed"}`}>
              <span className="flex min-w-0 items-center gap-3.5">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${enabled ? "bg-brand-soft text-brand-dark" : "bg-slate-100 text-slate-500"}`} aria-hidden="true">
                  <Clock3 className="h-[18px] w-[18px]" />
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold leading-5 text-slate-800">Récupérer automatiquement les nouveaux avis chaque semaine</span>
                  <span className="mt-1 block text-xs leading-5 text-slate-500">Une actualisation tous les sept jours, sans action de votre part.</span>
                </span>
              </span>
              <span className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors duration-200 ${enabled ? "bg-brand" : "bg-slate-300"}`} aria-hidden="true">
                <span className={`absolute left-1 h-5 w-5 rounded-full bg-white shadow-[0_2px_6px_rgba(15,23,42,.2)] transition-transform duration-200 ${enabled ? "translate-x-5" : "translate-x-0"}`} />
              </span>
            </label>
          </div>

          <div className="grid gap-3 px-5 py-5 sm:grid-cols-2 sm:px-8 sm:py-6 lg:px-9">
            <div className="flex items-start gap-3 rounded-2xl border border-slate-100 bg-white p-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-indigo-50 text-indigo-700" aria-hidden="true"><CalendarDays className="h-4 w-4" /></span>
              <span className="min-w-0"><span className="block text-xs font-medium text-slate-500">Fréquence</span><strong className="mt-1 block text-sm font-semibold text-[#172344]">Chaque semaine</strong></span>
            </div>
            <div className="flex items-start gap-3 rounded-2xl border border-slate-100 bg-white p-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-soft text-brand" aria-hidden="true"><Clock3 className="h-4 w-4" /></span>
              <span className="min-w-0"><span className="block text-xs font-medium text-slate-500">Dernière synchronisation réussie</span><strong className="mt-1 block text-sm font-semibold text-[#172344]">{formatDate(syncQuery.data?.last_run_at ?? null, false)}</strong></span>
            </div>
            <div className="flex items-start gap-3 rounded-2xl border border-slate-100 bg-white p-4 sm:col-span-2">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-soft text-brand" aria-hidden="true"><CalendarDays className="h-4 w-4" /></span>
              <span className="min-w-0"><span className="block text-xs font-medium text-slate-500">Prochaine actualisation</span><strong className="mt-1 block text-sm font-semibold text-[#172344]">{formatDate(syncQuery.data?.next_run_at ?? null, enabled)}</strong></span>
            </div>
          </div>

          {(syncFailed || job?.status === "failed") && (
            <div className="mx-5 mb-5 flex flex-col gap-3 rounded-2xl border border-red-200 bg-red-50/80 p-4 sm:mx-8 sm:flex-row sm:items-center sm:justify-between lg:mx-9" role="status" aria-live="polite">
              <div className="flex items-start gap-3 text-sm text-red-800">
                <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="font-medium">{GENERIC_ERROR}</span>
              </div>
              {syncQuery.data?.retry_job_id && !syncQuery.data.run_uncertain && (
                <Button
                  type="button"
                  variant="outline"
                  loading={retryMutation.isPending}
                  disabled={retryMutation.isPending}
                  onClick={() => retryMutation.mutate(syncQuery.data!.retry_job_id!)}
                  className="rounded-xl border-red-200 bg-white text-red-800 hover:bg-red-100"
                >
                  Réessayer
                </Button>
              )}
            </div>
          )}

          {syncMutation.isSuccess && (
            <p className="mx-5 mb-5 rounded-xl bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800 sm:mx-8 lg:mx-9" role="status">
              {syncMutation.variables ? "L'actualisation automatique est activée." : "L'actualisation automatique est désactivée."}
            </p>
          )}
          {(syncMutation.isError || syncQuery.isError) && <div className="mx-5 mb-5 sm:mx-8 lg:mx-9"><ErrorBox message={GENERIC_ERROR} /></div>}
        </section>
      </Card>
      <Card className="overflow-hidden">
        <div className="border-b border-slate-100 px-5 py-4 sm:px-7">
          <h2 className="text-base font-semibold text-ink">Dernières importations</h2>
          <p className="mt-1 text-xs text-slate-500">Date, avis ajoutés et état de chaque importation récente.</p>
        </div>
        {recentImports.isLoading ? <Spinner /> : !recentImports.data?.length ? <p className="px-5 py-8 text-center text-sm text-slate-500">Aucune importation récente.</p> : <ul className="divide-y divide-slate-100">
          {recentImports.data.slice(0, 5).map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 sm:px-7">
            <div><p className="text-sm font-medium text-ink">{formatDate(item.created_at, false)}</p><p className="mt-0.5 text-xs text-slate-500">{item.imported} avis ajoutés</p></div>
            <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${item.status === "completed" ? "bg-emerald-50 text-emerald-700" : item.status === "failed" ? "bg-red-50 text-red-700" : "bg-brand-soft text-brand-dark"}`}>{item.status === "completed" ? "Terminé" : item.status === "failed" ? "Échec" : ["pending", "processing"].includes(item.status) ? "En cours" : "État indisponible"}</span>
          </li>)}
        </ul>}
      </Card>
    </main>
  );
}
