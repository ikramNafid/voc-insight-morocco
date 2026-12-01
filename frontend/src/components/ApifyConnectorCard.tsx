import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Loader2, Play, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Spinner } from "@/components/ui";
import { get, post } from "@/services/api";
import type { ApifyReview, ApifyRun, ApifyStatus } from "@/types";
import { errMsg, fmtDate, isArabic } from "@/utils/format";

type RunResponse = { run: ApifyRun; storage?: string };
type ResultsResponse = { run: ApifyRun; items: ApifyReview[]; count: number; returned?: number; message?: string; rights_notice?: string };

const TERMINAL = new Set(["SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "TIMING-OUT"]);

function StatusBadge({ status }: { status: ApifyStatus | undefined }) {
  if (!status) return null;
  if (!status.configured) return <Badge tone="warn">Non configuré</Badge>;
  if (!status.rights_acknowledged) return <Badge tone="warn">Droits non validés</Badge>;
  return <Badge tone="pos">Configuré</Badge>;
}

const DEMO_REVIEWS: ApifyReview[] = [
  { review_text: "Service rapide et personnel accueillant.", rating: 5, review_date: "2026-11-20T10:00:00Z", author: "Client démo A", source: "apify_google_maps", external_review_id: "demo-1", business_name: "Établissement démo" },
  { review_text: "Bonne expérience, mais l'attente était un peu longue.", rating: 4, review_date: "2026-11-18T10:00:00Z", author: "Client démo B", source: "apify_google_maps", external_review_id: "demo-2", business_name: "Établissement démo" },
];

const MAX_REVIEWS_TEST = 5;
const POLL_INTERVAL_MS = 3000;
const POLL_TIMEOUT_MS = 120000;

export function ApifyConnectorCard() {
  const [url, setUrl] = useState("");
  const [maxReviews, setMaxReviews] = useState<number>(5);
  const [runId, setRunId] = useState<string | null>(null);
  const [reviews, setReviews] = useState<ApifyReview[]>([]);
  const [runError, setRunError] = useState<string | null>(null);
  const [demoMode, setDemoMode] = useState(false);
  const [pollStartedAt, setPollStartedAt] = useState<number | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);

  const status = useQuery({
    queryKey: ["apify-status"],
    queryFn: () => get<ApifyStatus>("/connectors/apify/status"),
  });

  const [testResult, setTestResult] = useState<{ ok: boolean; status: string; message: string; actor_id?: string; actor_name?: string | null; actor_title?: string | null } | null>(null);
  const testConn = useMutation({
    mutationFn: () => post<{ ok: boolean; status: string; message: string; actor_id?: string; actor_name?: string | null; actor_title?: string | null; actor_username?: string | null }>("/connectors/apify/test-connection"),
    onSuccess: (data) => setTestResult(data),
    onError: (e) => setTestResult({ ok: false, status: "error", message: errMsg(e) }),
  });

  const run = useMutation({
    mutationFn: (body: { url: string; max_reviews: number }) => post<RunResponse>("/connectors/apify/runs", body),
    onSuccess: (data) => {
      setRunError(null);
      setReviews([]);
      setDemoMode(false);
      setPollTimedOut(false);
      setPollStartedAt(Date.now());
      setRunId(data.run.run_id);
    },
    onError: (e) => setRunError(errMsg(e)),
  });

  const runStatus = useQuery({
    queryKey: ["apify-run", runId],
    enabled: !!runId && !!status.data?.rights_acknowledged && !pollTimedOut,
    queryFn: () => get<{ run: ApifyRun }>(`/connectors/apify/runs/${runId}`),
    refetchInterval: (q) => {
      const s = q.state.data?.run?.status;
      if (s && TERMINAL.has(s)) return false;
      if (pollStartedAt && Date.now() - pollStartedAt > POLL_TIMEOUT_MS) return false;
      return POLL_INTERVAL_MS;
    },
  });

  const currentRun = runStatus.data?.run;
  const succeeded = currentRun?.status === "SUCCEEDED";

  const results = useQuery({
    queryKey: ["apify-results", runId],
    enabled: !!runId && succeeded && !!status.data?.rights_acknowledged,
    queryFn: () => get<ResultsResponse>(`/connectors/apify/runs/${runId}/results`, { limit: MAX_REVIEWS_TEST }),
  });

  useEffect(() => {
    if (results.data?.items) setReviews(results.data.items.slice(0, MAX_REVIEWS_TEST));
  }, [results.data]);

  useEffect(() => {
    if (!runId || !pollStartedAt || pollTimedOut) return;
    const st = currentRun?.status;
    if (st && TERMINAL.has(st)) return;
    const t = window.setInterval(() => {
      if (Date.now() - pollStartedAt > POLL_TIMEOUT_MS) {
        setPollTimedOut(true);
        setRunError("Délai dépassé: le polling Apify a été arrêté après 2 minutes. Vérifiez le statut du run dans Apify ou réessayez.");
      }
    }, 2000);
    return () => window.clearInterval(t);
  }, [runId, pollStartedAt, pollTimedOut, currentRun?.status]);

  // Export CSV volontairement désactivé: droits de stockage/réutilisation non établis.

  const s = status.data;
  const isConfigured = !!s?.configured;
  const rightsValidated = !!s?.rights_acknowledged;
  const canEditSearch = true;
  const canLaunchRealRun = isConfigured && rightsValidated;
  const blocked = !rightsValidated;
  const canCollect = canLaunchRealRun;

  return (
    <Card className="mt-4 overflow-hidden">
      <div className="border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white px-5 py-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white shadow-sm text-brand-dark font-display font-bold">
              A
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-display text-lg font-semibold text-ink">Google Maps Reviews – Apify</h2>
                <StatusBadge status={s} />
                <Badge tone="gray">Fournisseur externe</Badge>
              </div>
              <p className="mt-0.5 text-sm text-slate-500">
                Recherche et récupération des avis d'établissements via un fournisseur externe, sous réserve des autorisations applicables.
              </p>
            </div>
          </div>
        </div>
      </div>

      <div className="space-y-5 p-5">
        {status.isLoading ? (
          <Spinner />
        ) : status.isError ? (
          <ErrorBox message={errMsg(status.error)} />
        ) : (
          <>
            <div className={`rounded-lg border px-4 py-3 text-sm ${blocked ? "border-warn/30 bg-warn-soft text-warn" : "border-slate-200 bg-slate-50 text-slate-700"}`}>
              <div className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-medium">{blocked ? "Collecte réelle bloquée par garde-fou droits" : "Garde-fou droits activé"}</p>
                  <p className="mt-1">{s?.rights_notice}</p>
                  <p className="mt-1 text-xs opacity-90">
                    Statut: {s?.configured ? "APIFY_API_TOKEN configuré" : "APIFY_API_TOKEN manquant"} · Actor: <code>{s?.actor_id}</code> ·
                    APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION={String(s?.rights_acknowledged)}.
                  </p>
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-medium text-ink">Tester la connexion Apify</p>
                  <p className="text-xs text-slate-500">Vérifie le token et l'accès à l'Actor via l'API Apify officielle. Aucun run, aucun dataset, aucun avis collecté.</p>
                </div>
                <Button variant="outline" onClick={() => { setTestResult(null); testConn.mutate(); }} loading={testConn.isPending}>
                  Tester la connexion Apify
                </Button>
              </div>
              {testResult && (
                <div className={`mt-3 rounded-md border px-3 py-2 text-sm ${testResult.ok ? "border-pos/30 bg-pos-soft text-pos" : "border-neg/30 bg-neg-soft text-neg"}`}>
                  <p className="font-medium">{testResult.ok ? "Connexion réussie" : "Échec du test"}</p>
                  <p>{testResult.message}</p>
                  {testResult.actor_id && <p className="mt-1 text-xs opacity-90">Actor: {testResult.actor_title || testResult.actor_name || testResult.actor_id} ({testResult.actor_id})</p>}
                </div>
              )}
            </div>

            {!s?.configured && (
              <div className="flex items-start gap-3 rounded-lg border border-warn/30 bg-warn-soft px-4 py-3 text-sm text-warn">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-medium">Apify non configuré côté serveur</p>
                  <p className="mt-0.5">Ajoutez <code>APIFY_API_TOKEN</code> dans <code>.env</code> puis recréez le backend: <code>docker compose up -d --force-recreate backend</code>. Le token reste côté serveur.</p>
                </div>
              </div>
            )}

            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
              <p className="text-sm font-medium text-ink">Collecte réelle Apify (test limité)</p>
              <p className="mt-1 text-xs text-slate-500">
                Saisissez une URL Google Maps (ou nom/place ID). Pour ce test, le nombre d'avis est plafonné à 5. La collecte réelle n'est lancée que si la configuration et les droits sont validés côté serveur.
              </p>
              <form
                className="mt-3 space-y-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  setRunError(null);
                  if (!url.trim()) return;
                  if (!canLaunchRealRun) {
                    setRunError("Collecte réelle bloquée: APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false ou configuration manquante. Le backend refuse la collecte (403). Validez les droits avant toute exécution réelle.");
                    return;
                  }
                  const safeMax = Math.max(1, Math.min(MAX_REVIEWS_TEST, Number(maxReviews) || MAX_REVIEWS_TEST));
                  setMaxReviews(safeMax);
                  setDemoMode(false);
                  run.mutate({ url: url.trim(), max_reviews: safeMax });
                }}
              >
                <div className="flex flex-col gap-3 sm:flex-row">
                  <Input
                    value={url}
                    onChange={(e) => { setUrl(e.target.value); if (runError) setRunError(null); }}
                    placeholder="URL Google Maps, place ID ou nom d'établissement"
                    aria-label="Établissement Google Maps"
                    disabled={!canEditSearch}
                  />
                  <label className="flex items-center gap-2 text-xs text-slate-600 sm:w-44">
                    <span className="shrink-0">Avis (max 5)</span>
                    <Input
                      type="number"
                      min={1}
                      max={MAX_REVIEWS_TEST}
                      value={maxReviews}
                      onChange={(e) => setMaxReviews(Math.max(1, Math.min(MAX_REVIEWS_TEST, Number(e.target.value) || 1)))}
                      aria-label="Nombre d'avis"
                      className="w-20"
                    />
                  </label>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" loading={run.isPending} disabled={!url.trim()} title={!canLaunchRealRun ? "Collecte réelle bloquée: validation des droits requise" : undefined}>
                    <Play className="h-4 w-4" />Lancer une collecte réelle
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      setRunError(null);
                      setRunId(null);
                      setPollTimedOut(false);
                      setPollStartedAt(null);
                      setDemoMode(true);
                      setReviews(DEMO_REVIEWS.slice(0, Math.max(1, Math.min(MAX_REVIEWS_TEST, Number(maxReviews) || MAX_REVIEWS_TEST))));
                    }}
                    disabled={!url.trim()}
                  >
                    Démo
                  </Button>
                </div>
              </form>
              <div className="mt-2 space-y-1 text-xs text-slate-500">
                <p><span className="font-medium">Saisie:</span> {canEditSearch ? "active" : "désactivée"} · <span className="font-medium">Collecte réelle:</span> {canLaunchRealRun ? "autorisée" : "bloquée (droits non validés ou config manquante)"}.</p>
                {blocked && <p className="text-warn">Blocage droits: aucun appel Apify réel n'est effectué. Le backend conserve le garde-fou 403. Ne pas modifier APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION silencieusement.</p>}
                <p>Aucun stockage PostgreSQL ni export CSV des avis Google n'est effectué par ce flux tant que les droits de stockage/réutilisation ne sont pas établis.</p>
                {demoMode && <p className="text-brand-dark"><span className="font-medium">Mode démonstration:</span> données fictives affichées localement, aucun appel Apify, aucun enregistrement PostgreSQL.</p>}
              </div>
              {runError && <div className="mt-3"><ErrorBox message={runError} /></div>}
            </div>

            {demoMode && !runId && (
              <section className="rounded-lg border border-brand/30 bg-brand-soft/20 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-ink">Résultats démonstration</h3>
                    <p className="text-xs text-slate-500">Données fictives — aucun appel Apify, aucun enregistrement PostgreSQL, aucun export réel.</p>
                  </div>
                  <Badge tone="brand">Démo</Badge>
                </div>
                <ul className="space-y-3">
                  {reviews.map((r, i) => (
                    <li key={r.external_review_id || `${r.author}-${r.review_date}-${i}`} className="rounded-lg border border-slate-200 bg-white p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="font-medium text-ink">{r.author || "Auteur inconnu"}</p>
                          <p className="text-xs text-slate-500">{r.review_date ? fmtDate(r.review_date) : "Date indisponible"}{r.rating != null ? ` · ${r.rating}/5` : ""}</p>
                        </div>
                        <Badge tone="warn">Apify (démo)</Badge>
                      </div>
                      {r.review_text ? (
                        <p className="mt-2 whitespace-pre-line text-sm text-slate-700" dir={isArabic(r.review_text) ? "rtl" : "ltr"}>{r.review_text}</p>
                      ) : (
                        <p className="mt-2 text-sm italic text-slate-400">Avis sans texte.</p>
                      )}
                      {r.business_name && <p className="mt-2 text-xs text-slate-400">{r.business_name}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {runId && (
              <section className="rounded-lg border border-slate-200 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-ink">Exécution réelle Apify</h3>
                    <p className="text-xs text-slate-500">Run ID: <code>{runId}</code></p>
                  </div>
                  <div className="flex items-center gap-2">
                    {currentRun?.status && <Badge tone={succeeded ? "pos" : TERMINAL.has(currentRun.status) ? "neg" : "warn"}>{currentRun.status}</Badge>}
                  </div>
                </div>

                {!TERMINAL.has(currentRun?.status || "") && !pollTimedOut && (
                  <div className="flex items-center gap-2 text-sm text-slate-600">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Collecte en cours… statut: {currentRun?.status || "INITIALISATION"}. Polling limité (3s) avec timeout 2 min.
                  </div>
                )}
                {pollTimedOut && <ErrorBox message="Timeout polling: arrêt après 2 minutes. Aucun faux résultat affiché." />}
                {runStatus.isError && <ErrorBox message={errMsg(runStatus.error)} />}
                {results.isError && <ErrorBox message={errMsg(results.error)} />}

                {succeeded && (
                  <>
                    <p className="text-sm text-slate-600">
                      Avis retournés (réel): <span className="font-semibold text-ink">{results.data?.returned ?? reviews.length}</span> / {MAX_REVIEWS_TEST} demandés max.
                    </p>
                    {reviews.length ? (
                      <ul className="space-y-3">
                        {reviews.slice(0, MAX_REVIEWS_TEST).map((r, i) => (
                          <li key={r.external_review_id || `${r.author}-${r.review_date}-${i}`} className="rounded-lg border border-slate-200 bg-white p-4">
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div>
                                <p className="font-medium text-ink">{r.author || "Auteur inconnu"}</p>
                                <p className="text-xs text-slate-500">{r.review_date ? fmtDate(r.review_date) : "Date indisponible"}{r.rating != null ? ` · ${r.rating}/5` : ""}</p>
                              </div>
                              <div className="flex items-center gap-2">
                                <Badge tone="warn">Apify</Badge>
                                {r.review_url && <a href={r.review_url} target="_blank" rel="noreferrer" className="text-xs text-brand hover:underline inline-flex items-center gap-1">Source <ExternalLink className="h-3 w-3" /></a>}
                              </div>
                            </div>
                            {r.review_text ? (
                              <p className="mt-2 whitespace-pre-line text-sm text-slate-700" dir={isArabic(r.review_text) ? "rtl" : "ltr"}>{r.review_text}</p>
                            ) : (
                              <p className="mt-2 text-sm italic text-slate-400">Avis sans texte.</p>
                            )}
                            {r.business_name && <p className="mt-2 text-xs text-slate-400">{r.business_name}</p>}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <EmptyState title="Aucun résultat" desc={results.data?.message || "Aucun avis retourné par cette exécution."} />
                    )}
                    <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
                      Résultats réels Apify affichés temporairement (pas de stockage PostgreSQL, pas d'export CSV). Export/stockage bloqués tant que les droits de stockage/réutilisation ne sont pas établis.
                    </div>
                  </>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </Card>
  );
}