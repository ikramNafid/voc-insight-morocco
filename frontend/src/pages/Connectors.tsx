import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCircle2, Facebook, Instagram, MapPin, Music2, Plug, RefreshCw, Unplug } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { GoogleLogo } from "@/components/GoogleLogo";
import { ApifyConnectorCard } from "@/components/ApifyConnectorCard";
import { GooglePlacesCard } from "@/components/GooglePlacesCard";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Modal, PageHeader, Spinner, Table, Td, Th, statusTone } from "@/components/ui";
import { get, post } from "@/services/api";
import type { ConnectorSummary, GoogleLocation, GoogleLocationsResponse, SyncRun } from "@/types";
import { cn } from "@/utils/cn";
import { errMsg, fmtDateTime } from "@/utils/format";

const STATUS_FR: Record<string, string> = {
  not_configured: "Non configuré",
  not_connected: "Non connecté",
  connected: "Connecté",
  syncing: "Synchronisation en cours",
  error: "Erreur",
  expired: "Autorisation expirée",
};
const RUN_FR: Record<string, string> = { running: "En cours", completed: "Réussie", failed: "Échouée" };
const OTHER_ICON: Record<string, typeof Plug> = { facebook: Facebook, instagram: Instagram, tiktok: Music2 };

function RunStatusBadge({ status }: { status: string }) {
  return <Badge tone={statusTone(status)}>{RUN_FR[status] || status}</Badge>;
}

function InfoTile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3.5 py-3">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1 font-display text-lg font-semibold leading-tight text-ink">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

function RunPanel({ run }: { run: SyncRun }) {
  const tone = run.status === "failed"
    ? "border-neg/30 bg-neg-soft"
    : run.status === "running"
      ? "border-warn/30 bg-warn-soft"
      : "border-slate-200 bg-slate-50";
  return (
    <div className={cn("mt-3 rounded-lg border px-3.5 py-3 text-sm", tone)}>
      <div className="flex flex-wrap items-center gap-2">
        <RunStatusBadge status={run.status} />
        <span className="text-slate-600">{fmtDateTime(run.finished_at || run.started_at)}</span>
        {run.location_titles.length > 0 && <span className="text-slate-500">· {run.location_titles.join(", ")}</span>}
      </div>
      {run.status === "running" && <p className="mt-1.5 text-warn">La collecte est en cours… Cette page se met à jour automatiquement.</p>}
      {run.status === "completed" && (
        <p className="mt-1.5 text-slate-700">
          {run.total_fetched} avis lus · <b>{run.imported}</b> importés · <b>{run.updated}</b> mis à jour · {run.duplicates} inchangés
        </p>
      )}
      {run.status === "failed" && <p className="mt-1.5 break-words text-neg">{run.error || "Échec inconnu."}</p>}
    </div>
  );
}

export default function Connectors() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [flash, setFlash] = useState<{ ok: boolean; message: string } | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  useEffect(() => {
    const result = params.get("google");
    if (!result) return;
    const reason = params.get("reason");
    setFlash(result === "connected"
      ? { ok: true, message: "Compte Google connecté. Chargez vos établissements, sélectionnez-en un puis lancez la synchronisation." }
      : { ok: false, message: reason || "La connexion Google a échoué." });
    const next = new URLSearchParams(params);
    next.delete("google");
    next.delete("reason");
    setParams(next, { replace: true });
  }, [params, setParams]);

  const conns = useQuery({
    queryKey: ["connectors"],
    queryFn: () => get<ConnectorSummary[]>("/connectors"),
    refetchInterval: (q) => (q.state.data?.some((c) => c.status === "syncing") ? 3000 : false),
  });
  const google = conns.data?.find((c) => c.kind === "google_maps");

  const locs = useQuery({
    queryKey: ["google-locations"],
    enabled: !!google?.connected,
    queryFn: () => get<GoogleLocationsResponse>("/connectors/google_maps/locations"),
    staleTime: 60_000,
    retry: false,
  });

  const runs = useQuery({
    queryKey: ["google-sync-runs"],
    enabled: !!google,
    queryFn: () => get<SyncRun[]>("/connectors/google_maps/sync-runs"),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 3000 : false),
  });

  const start = useMutation({
    mutationFn: () => get<{ authorization_url: string }>("/connectors/google_maps/oauth/start"),
    onSuccess: (d) => { window.location.assign(d.authorization_url); },
  });
  const refreshLocations = useMutation({
    mutationFn: () => get<GoogleLocationsResponse>("/connectors/google_maps/locations", { refresh: true }),
    onSuccess: (d) => {
      qc.setQueryData(["google-locations"], d);
      qc.invalidateQueries({ queryKey: ["connectors"] });
    },
  });
  const selectLocation = useMutation({
    mutationFn: (v: { id: number; selected: boolean }) => post<GoogleLocation>(`/connectors/google_maps/locations/${v.id}/select`, { selected: v.selected }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["google-locations"] });
      qc.invalidateQueries({ queryKey: ["connectors"] });
    },
  });
  const sync = useMutation({
    mutationFn: () => post<SyncRun>("/connectors/google_maps/sync", { run_analysis: true }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["connectors"] });
      qc.invalidateQueries({ queryKey: ["google-sync-runs"] });
      qc.invalidateQueries({ queryKey: ["google-locations"] });
    },
  });
  const disconnect = useMutation({
    mutationFn: () => post("/connectors/google_maps/oauth/disconnect"),
    onSuccess: () => {
      setConfirmDisconnect(false);
      qc.invalidateQueries({ queryKey: ["connectors"] });
      qc.removeQueries({ queryKey: ["google-locations"] });
    },
  });

  const actionError = start.error || refreshLocations.error || selectLocation.error || sync.error || disconnect.error;
  const lastRun = google?.last_sync ?? runs.data?.[0] ?? null;
  const syncing = google?.status === "syncing" || runs.data?.some((r) => r.status === "running") || sync.isPending;
  const others = conns.data?.filter((c) => c.kind !== "google_maps") ?? [];

  if (conns.isLoading) return <Spinner />;
  if (conns.isError) return <ErrorBox message={errMsg(conns.error)} />;
  if (!google) return <ErrorBox message="Le connecteur Google Business Profile est indisponible." />;

  const redirectUri = google.oauth_redirect_uri || "http://localhost:8000/api/v1/connectors/google_maps/oauth/callback";
  const missingEnv = google.missing_env ?? [];
  const connectLabel = google.status === "expired" ? "Reconnecter Google" : "Connecter Google";

  return (
    <>
      <PageHeader
        title="Connecteurs"
        desc="Ces intégrations utilisent les API officielles. Aucune connexion n'est simulée : seuls les connecteurs réellement configurés et autorisés peuvent collecter des données."
      />

      {flash && (
        <div className="mb-4">
          {flash.ok
            ? <div className="flex items-center gap-2 rounded-md border border-pos/30 bg-pos-soft px-3 py-2 text-sm text-pos"><CheckCircle2 className="h-4 w-4" />{flash.message}</div>
            : <ErrorBox message={flash.message} />}
        </div>
      )}
      {actionError && <div className="mb-4"><ErrorBox message={errMsg(actionError)} /></div>}

      <Card className="overflow-hidden">
        <div className="border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white px-5 py-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 items-start gap-3">
              <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white shadow-sm">
                <GoogleLogo className="h-7 w-7" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-display text-lg font-semibold text-ink">Google Business Profile</h2>
                  <Badge tone={statusTone(google.status)}>{STATUS_FR[google.status] || google.status}</Badge>
                </div>
                <p className="mt-0.5 text-sm text-slate-500">Collectez les avis clients de vos établissements Google et consultez-les dans VoC Insight.</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {!google.credentials_configured ? (
                <div className="flex flex-col items-end gap-1">
                  <Button size="sm" variant="outline" disabled title="Renseignez GOOGLE_CLIENT_ID et GOOGLE_CLIENT_SECRET côté serveur pour activer la connexion.">
                    <GoogleLogo className="h-4 w-4" />Connecter Google
                  </Button>
                  <span className="flex items-center gap-1 text-[11px] font-medium text-warn">
                    <AlertTriangle className="h-3 w-3" />Configuration serveur requise
                  </span>
                </div>
              ) : google.connected ? (
                <>
                  <Button asChild size="sm" variant="soft"><Link to="/app/reviews">Voir les avis</Link></Button>
                  <Button size="sm" variant="outline" onClick={() => start.mutate()} loading={start.isPending}>Reconnecter</Button>
                  <Button size="sm" variant="ghost" onClick={() => setConfirmDisconnect(true)} disabled={syncing}>
                    <Unplug className="h-3.5 w-3.5" />Déconnecter
                  </Button>
                </>
              ) : (
                <>
                  <Button size="sm" onClick={() => start.mutate()} loading={start.isPending}>
                    <span className="rounded-full bg-white p-0.5"><GoogleLogo className="h-4 w-4" /></span>
                    {connectLabel}
                  </Button>
                  {google.status === "expired" && (
                    <Button size="sm" variant="ghost" onClick={() => setConfirmDisconnect(true)}><Unplug className="h-3.5 w-3.5" />Déconnecter</Button>
                  )}
                </>
              )}
            </div>
          </div>
        </div>

        <div className="space-y-5 p-5">
          {!google.credentials_configured ? (
            <div className="space-y-3">
              <div className="flex items-start gap-3 rounded-lg border border-warn/30 bg-warn-soft px-4 py-3 text-sm text-warn">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-medium">Le connecteur n'est pas configuré côté serveur</p>
                  <p className="mt-0.5">
                    La connexion Google ne peut pas démarrer tant que les identifiants OAuth de l'application ne sont pas renseignés.
                    Aucune connexion simulée n'est proposée.
                  </p>
                  {missingEnv.length > 0 && (
                    <p className="mt-1">
                      Variables manquantes : <code className="rounded bg-white/60 px-1 py-0.5 font-mono text-xs">{missingEnv.join(", ")}</code>
                    </p>
                  )}
                </div>
              </div>

              <section className="rounded-lg border border-slate-200 p-4">
                <h3 className="font-semibold text-ink">Configurer la connexion Google</h3>
                <ol className="mt-3 space-y-3 text-sm text-slate-600">
                  <li>
                    <b>1.</b> Dans Google Cloud Console, activez la Google Business Profile API et créez un identifiant OAuth de type « Application Web ».
                  </li>
                  <li>
                    <b>2.</b> Ajoutez cette URI de redirection autorisée :{" "}
                    <code className="break-all rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-ink">{redirectUri}</code>
                  </li>
                  <li>
                    <b>3.</b> Renseignez les variables dans le fichier <code className="font-mono text-xs">.env</code> à la racine du projet :
                    <pre className="mt-1.5 overflow-x-auto rounded-md bg-ink px-3 py-2 text-xs leading-relaxed text-indigo-100">{`GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_REDIRECT_URI=${redirectUri}`}</pre>
                  </li>
                  <li>
                    <b>4.</b> Recréez le backend pour recharger les variables. Un simple <code className="font-mono text-xs">restart</code> ne relit pas <code className="font-mono text-xs">.env</code> :
                    <pre className="mt-1.5 overflow-x-auto rounded-md bg-ink px-3 py-2 text-xs text-indigo-100">docker compose up -d --force-recreate backend</pre>
                  </li>
                </ol>
                <p className="mt-3 text-xs text-slate-500">
                  Après rechargement, le bouton « Connecter Google » devient actif. L'accès à la Google Business Profile API doit également être approuvé par Google (un quota de 0 QPM indique un projet non approuvé).
                </p>
              </section>
            </div>
          ) : !google.connected ? (
            <div className="space-y-4">
              {google.status === "expired" && (
                <div className="rounded-lg border border-neg/30 bg-neg-soft px-4 py-3 text-sm text-neg">
                  <p className="font-medium">Autorisation Google expirée ou révoquée</p>
                  <p className="mt-0.5">Reconnectez votre compte pour reprendre la collecte des avis. Les avis déjà importés restent consultables.</p>
                </div>
              )}
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium text-ink">Connectez votre compte Google Business Profile</p>
                    <p className="mt-1 text-sm text-slate-600">{google.note}</p>
                  </div>
                  <Button onClick={() => start.mutate()} loading={start.isPending}>
                    <span className="rounded-full bg-white p-0.5"><GoogleLogo className="h-4 w-4" /></span>
                    {connectLabel}
                  </Button>
                </div>
                <ol className="mt-3 grid gap-2 text-sm text-slate-600 sm:grid-cols-3">
                  {[
                    "Autorisez l'accès en lecture à vos fiches Google.",
                    "Sélectionnez le ou les établissements à suivre.",
                    "Synchronisez leurs avis dans VoC Insight.",
                  ].map((step, i) => (
                    <li key={step} className="flex items-start gap-2 rounded-md border border-slate-200 bg-white px-3 py-2">
                      <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-soft text-xs font-semibold text-brand-dark">{i + 1}</span>
                      <span>{step}</span>
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <InfoTile label="Comptes Google" value={locs.data ? locs.data.accounts : "—"} hint="accessibles avec cette autorisation" />
                <InfoTile
                  label="Établissements"
                  value={google.locations_count}
                  hint={`${google.selected_count} sélectionné${google.selected_count > 1 ? "s" : ""}`}
                />
                <InfoTile
                  label="Dernière synchronisation"
                  value={<span className="text-base">{fmtDateTime(google.last_sync_at || lastRun?.finished_at || lastRun?.started_at)}</span>}
                  hint={lastRun ? (RUN_FR[lastRun.status] || lastRun.status) : "Aucune collecte"}
                />
                <InfoTile label="Statut du connecteur" value={STATUS_FR[google.status] || google.status} hint="Google Business Profile" />
              </div>

              <section className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-ink">Établissements</h3>
                    <p className="text-sm text-slate-500">Sélectionnez un ou plusieurs établissements à synchroniser.</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {google.selected_count > 0 && <Badge tone="brand">{google.selected_count} sélectionné{google.selected_count > 1 ? "s" : ""}</Badge>}
                    <Button size="sm" variant="outline" onClick={() => refreshLocations.mutate()} loading={refreshLocations.isPending}>
                      <RefreshCw className="h-3.5 w-3.5" />Actualiser
                    </Button>
                  </div>
                </div>

                {locs.isLoading ? (
                  <Spinner label="Chargement des établissements…" />
                ) : locs.isError ? (
                  <div className="space-y-2">
                    <ErrorBox message={errMsg(locs.error)} />
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" variant="outline" onClick={() => refreshLocations.mutate()} loading={refreshLocations.isPending}>Réessayer</Button>
                      <Button size="sm" onClick={() => start.mutate()} loading={start.isPending}>Reconnecter Google</Button>
                    </div>
                  </div>
                ) : !locs.data?.locations.length ? (
                  <EmptyState
                    title="Aucun établissement disponible"
                    desc="Aucun établissement Google Business Profile n'est accessible avec ce compte. Vérifiez que ce compte est bien gestionnaire d'une fiche, puis actualisez."
                    action={<Button size="sm" variant="outline" onClick={() => refreshLocations.mutate()} loading={refreshLocations.isPending}><RefreshCw className="h-3.5 w-3.5" />Actualiser</Button>}
                  />
                ) : (
                  <div className={cn("grid gap-3 sm:grid-cols-2 xl:grid-cols-3", locs.isFetching && "opacity-60")}>
                    {locs.data.locations.map((loc) => {
                      const busy = selectLocation.isPending && selectLocation.variables?.id === loc.id;
                      return (
                        <button
                          key={loc.id}
                          type="button"
                          aria-pressed={loc.is_selected}
                          disabled={selectLocation.isPending}
                          onClick={() => selectLocation.mutate({ id: loc.id, selected: !loc.is_selected })}
                          className={cn(
                            "group rounded-lg border p-4 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-60",
                            loc.is_selected ? "border-brand bg-brand-soft/40 shadow-sm" : "border-slate-200 bg-white hover:border-brand/40 hover:bg-slate-50"
                          )}
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <p className="truncate font-medium text-ink">{loc.title}</p>
                              {loc.address && <p className="mt-0.5 text-xs text-slate-500">{loc.address}</p>}
                              {loc.account_id && <p className="mt-1 truncate text-[11px] text-slate-400">Compte {loc.account_id}</p>}
                            </div>
                            {busy ? (
                              <RefreshCw className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-brand" />
                            ) : (
                              <span className={cn("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border", loc.is_selected ? "border-brand bg-brand text-white" : "border-slate-300 bg-white")}>
                                {loc.is_selected && <Check className="h-3 w-3" />}
                              </span>
                            )}
                          </div>
                          <div className="mt-3 flex items-center justify-between gap-2">
                            <Badge tone={loc.is_selected ? "brand" : "gray"}>{loc.is_selected ? "Sélectionné" : "Cliquer pour sélectionner"}</Badge>
                            <MapPin className={cn("h-3.5 w-3.5", loc.is_selected ? "text-brand" : "text-slate-300")} />
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-ink">Synchronisation des avis</h3>
                    <p className="mt-0.5 text-sm text-slate-500">Importe les avis des établissements sélectionnés. Les avis existants sont mis à jour, jamais dupliqués.</p>
                  </div>
                  <Button onClick={() => sync.mutate()} loading={syncing} disabled={!google.selected_count || syncing}>
                    <RefreshCw className={cn("h-4 w-4", syncing && "animate-spin")} />Synchroniser les avis
                  </Button>
                </div>

                {!google.selected_count && (
                  <p className="mt-2 text-xs text-warn">Sélectionnez au moins un établissement pour lancer la synchronisation.</p>
                )}
                {sync.isError && <div className="mt-3"><ErrorBox message={errMsg(sync.error)} /></div>}
                {lastRun ? (
                  <RunPanel run={lastRun} />
                ) : (
                  <p className="mt-3 text-sm text-slate-500">Aucune synchronisation effectuée pour le moment.</p>
                )}
              </section>
            </>
          )}

          <details className="text-sm">
            <summary className="cursor-pointer text-brand">Autorisations et configuration serveur</summary>
            <p className="mt-2 text-xs text-slate-500">{google.docs}</p>
            <p className="mt-2 text-xs"><b>Autorisations demandées :</b> {google.scopes.join(", ")}</p>
            <p className="mt-1 text-xs">
              <b>Variables serveur :</b> <code>{google.required_env.join(", ")}</code>
              {google.credentials_configured
                ? <span className="text-pos"> — configurées</span>
                : <span className="text-warn"> — manquantes : {missingEnv.join(", ") || "non détectées"}</span>}
            </p>
            {google.oauth_redirect_uri && (
              <p className="mt-1 text-xs"><b>URI de redirection OAuth :</b> <code className="break-all">{google.oauth_redirect_uri}</code></p>
            )}
          </details>
        </div>
      </Card>

      <Card className="mt-4">
        <CardHeader
          title="Historique des synchronisations"
          desc="30 dernières collectes Google Business Profile."
          action={<Button size="sm" variant="ghost" onClick={() => runs.refetch()} loading={runs.isFetching}><RefreshCw className="h-3.5 w-3.5" />Actualiser</Button>}
        />
        {runs.isLoading ? (
          <Spinner />
        ) : runs.isError ? (
          <div className="p-4"><ErrorBox message={errMsg(runs.error)} /></div>
        ) : !runs.data?.length ? (
          <EmptyState title="Aucune synchronisation" desc="L'historique apparaîtra après la première collecte d'avis." />
        ) : (
          <Table>
            <thead>
              <tr><Th>Date et heure</Th><Th>Établissement(s)</Th><Th>Statut</Th><Th>Récupérés</Th><Th>Importés</Th><Th>Mis à jour</Th><Th>Erreur</Th></tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id}>
                  <Td className="whitespace-nowrap">{fmtDateTime(r.finished_at || r.started_at)}</Td>
                  <Td className="max-w-[220px]">
                    {r.location_titles.length ? <span className="line-clamp-2">{r.location_titles.join(", ")}</span> : <span className="text-slate-400">—</span>}
                  </Td>
                  <Td><RunStatusBadge status={r.status} /></Td>
                  <Td className="tabular-nums">{r.total_fetched}</Td>
                  <Td className="tabular-nums">{r.imported}</Td>
                  <Td className="tabular-nums">{r.updated}</Td>
                  <Td className="max-w-[260px]"><span className={cn("break-words", r.error ? "text-neg" : "text-slate-400")}>{r.error || "—"}</span></Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <GooglePlacesCard />
      <ApifyConnectorCard />

      {others.length > 0 && (
        <section className="mt-6">
          <h2 className="mb-3 font-display text-base font-semibold text-ink">Autres connecteurs</h2>
          <div className="grid gap-4 md:grid-cols-3">
            {others.map((c) => {
              const Icon = OTHER_ICON[c.kind] || Plug;
              return (
                <Card key={c.kind} className="p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="rounded-lg bg-slate-100 p-2.5"><Icon className="h-5 w-5 text-ink" /></div>
                      <div>
                        <h3 className="font-semibold">{c.label}</h3>
                        <p className="text-xs text-slate-500">Non disponible dans cette version</p>
                      </div>
                    </div>
                    <Badge tone={statusTone(c.status)}>{STATUS_FR[c.status] || c.status}</Badge>
                  </div>
                  <p className="mt-4 text-sm text-slate-600">{c.note}</p>
                  <div className="mt-4">
                    <Button size="sm" variant="outline" disabled>{c.credentials_configured ? "Non implémenté" : "Non configuré"}</Button>
                  </div>
                </Card>
              );
            })}
          </div>
        </section>
      )}

      <Modal open={confirmDisconnect} onOpenChange={setConfirmDisconnect} title="Déconnecter Google Business Profile">
        <div className="space-y-3 text-sm text-slate-600">
          <p>Le compte Google sera déconnecté et la collecte des avis s'arrêtera. Vous pourrez reconnecter un compte à tout moment.</p>
          <p className="rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-500">Les avis déjà importés et l'historique des synchronisations sont conservés.</p>
          {disconnect.isError && <ErrorBox message={errMsg(disconnect.error)} />}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="outline" onClick={() => setConfirmDisconnect(false)}>Annuler</Button>
          <Button variant="danger" onClick={() => disconnect.mutate()} loading={disconnect.isPending} disabled={syncing}>Déconnecter</Button>
        </div>
      </Modal>
    </>
  );
}
