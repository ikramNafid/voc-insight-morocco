import { useQuery } from "@tanstack/react-query";
import { MapPin, MessageSquareQuote, RefreshCw, Search, Star } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { GoogleLogo } from "@/components/GoogleLogo";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, PageHeader, Pager, Select, Spinner, Stat } from "@/components/ui";
import { get } from "@/services/api";
import type { ConnectorSummary, FeedbackRow, ReviewLocation } from "@/types";
import { errMsg, fmtDate, fmtDateTime, isArabic } from "@/utils/format";

const PAGE_SIZE = 10;
const RUN_FR: Record<string, string> = { running: "En cours", completed: "Réussie", failed: "Échouée" };
const SOURCE_OPTIONS = [
  { value: "google_maps", label: "Google Business Profile" },
  { value: "apify_google_maps", label: "Google Maps – Apify" },
  { value: "google_maps,apify_google_maps", label: "Toutes sources Google" },
] as const;

function Stars({ value }: { value: number | null }) {
  if (value == null) return <span className="text-xs text-slate-400">Note non disponible</span>;
  const rounded = Math.round(value);
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`Note ${value} sur 5`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Star key={n} className={n <= rounded ? "h-3.5 w-3.5 fill-amber-400 text-amber-400" : "h-3.5 w-3.5 text-slate-200"} />
      ))}
      <span className="ml-1 tabular-nums text-slate-500">{value}/5</span>
    </span>
  );
}

function ReviewCard({ review: r }: { review: FeedbackRow }) {
  const author = r.author?.trim() || "Avis anonyme";
  const initial = author.charAt(0).toUpperCase();
  const text = r.text?.trim();
  return (
    <li className="p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-soft font-display text-sm font-semibold text-brand-dark">{initial}</div>
          <div className="min-w-0">
            <p className="truncate font-medium text-ink">{author}</p>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Stars value={r.rating} />
              <span>{fmtDate(r.date)}</span>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {r.source === "apify_google_maps" ? (
            <Badge tone="warn">Apify · Google Maps</Badge>
          ) : (
            <Badge tone="brand"><GoogleLogo className="h-3 w-3" />Google Business Profile</Badge>
          )}
          {r.location?.title && <Badge><MapPin className="h-3 w-3" />{r.location.title}</Badge>}
          {r.business_id && !r.location?.title && <Badge><MapPin className="h-3 w-3" />{r.business_id}</Badge>}
        </div>
      </div>

      {text ? (
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-700" dir={isArabic(text) ? "rtl" : "ltr"}>{text}</p>
      ) : (
        <p className="mt-3 text-sm italic text-slate-400">Avis sans commentaire (note uniquement).</p>
      )}

      {r.owner_reply && (
        <div className="mt-3 rounded-lg border-l-2 border-brand bg-slate-50 px-3 py-2">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-brand-dark"><MessageSquareQuote className="h-3.5 w-3.5" />Réponse du propriétaire</p>
          <p className="mt-1 whitespace-pre-line text-sm text-slate-700" dir={isArabic(r.owner_reply) ? "rtl" : "ltr"}>{r.owner_reply}</p>
          {r.owner_reply_at && <p className="mt-1 text-[11px] text-slate-400">{fmtDate(r.owner_reply_at)}</p>}
        </div>
      )}

      {r.location?.address && <p className="mt-2 text-xs text-slate-400">{r.location.address}</p>}
    </li>
  );
}

export default function Reviews() {
  const [f, setF] = useState({ q: "", location_id: "", rating: "", start: "", end: "", source: "google_maps" });
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);

  const params = {
    source: f.source,
    sort: "date",
    order: "desc",
    page,
    page_size: PAGE_SIZE,
    ...(f.q ? { q: f.q } : {}),
    ...(f.location_id ? { location_id: Number(f.location_id) } : {}),
    ...(f.rating ? { rating: Number(f.rating) } : {}),
    ...(f.start ? { start: `${f.start}T00:00:00Z` } : {}),
    ...(f.end ? { end: `${f.end}T23:59:59Z` } : {}),
  };

  const reviews = useQuery({
    queryKey: ["reviews", params],
    queryFn: () => get<{ total: number; items: FeedbackRow[] }>("/feedbacks", params),
    placeholderData: (p) => p,
  });
  const total = useQuery({
    queryKey: ["reviews-total", f.source],
    queryFn: () => get<{ total: number }>("/feedbacks", { source: f.source, page_size: 1 }),
  });
  const locations = useQuery({
    queryKey: ["review-locations"],
    queryFn: () => get<ReviewLocation[]>("/feedbacks/locations"),
  });
  const connectors = useQuery({
    queryKey: ["connectors"],
    queryFn: () => get<ConnectorSummary[]>("/connectors"),
  });

  const google = connectors.data?.find((c) => c.kind === "google_maps");
  const lastSync = google?.last_sync;
  const hasFilters = !!(f.q || f.location_id || f.rating || f.start || f.end);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
    setF({ ...f, [k]: e.target.value });
    setPage(1);
  };
  const reset = () => {
    setF({ q: "", location_id: "", rating: "", start: "", end: "", source: "google_maps" });
    setQ("");
    setPage(1);
  };
  const refreshAll = () => {
    reviews.refetch();
    total.refetch();
    locations.refetch();
    connectors.refetch();
  };

  return (
    <>
      <PageHeader
        title="Avis clients"
        desc="Avis collectés par provenance (Google Business Profile ou import Apify autorisé), avec filtres et traçabilité."
        actions={<Button variant="outline" onClick={refreshAll} loading={reviews.isFetching || connectors.isFetching}><RefreshCw className="h-4 w-4" />Actualiser</Button>}
      />

      {google && !google.connected && f.source.includes("google_maps") && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-brand/20 bg-brand-soft/50 px-4 py-3 text-sm">
          <div className="flex items-start gap-2">
            <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
            <div>
              <p className="font-medium text-ink">
                {google.status === "expired" ? "Autorisation Google expirée" : google.status === "not_configured" ? "Connecteur Google non configuré" : "Aucun compte Google connecté"}
              </p>
              <p className="text-slate-600">
                {google.status === "expired"
                  ? "Reconnectez le compte pour reprendre la collecte. Les avis déjà importés restent consultables."
                  : google.status === "not_configured"
                    ? "Le connecteur doit être configuré côté serveur avant de pouvoir collecter des avis."
                    : "Connectez votre compte pour importer les avis de vos établissements. Les avis déjà collectés restent consultables."}
              </p>
            </div>
          </div>
          <Button asChild size="sm" variant="soft"><Link to="/app/connectors">Gérer la connexion</Link></Button>
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Stat label="Avis affichés" value={total.data?.total ?? "—"} sub={f.source === "apify_google_maps" ? "Source Apify (importés)" : f.source === "google_maps" ? "Source Google Business Profile" : "Sources Google collectées/importées"} />
        <Stat
          label="Établissements connectés"
          value={google ? google.locations_count : "—"}
          sub={google ? `${google.selected_count} sélectionné${google.selected_count > 1 ? "s" : ""} pour la synchronisation` : "Connecteur GBP indisponible"}
        />
        <Stat
          label="Dernière synchronisation GBP"
          value={<span className="text-base">{lastSync ? fmtDateTime(lastSync.finished_at || lastSync.started_at) : "—"}</span>}
          sub={lastSync ? (RUN_FR[lastSync.status] || lastSync.status) : "Aucune collecte"}
          tone={lastSync?.status === "failed" ? "neg" : lastSync?.status === "running" ? "neu" : undefined}
        />
      </div>

      <Card className="mb-4 p-4">
        <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => { e.preventDefault(); setF({ ...f, q }); setPage(1); }}>
          <div className="relative sm:col-span-2">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <Input className="pl-9" placeholder="Rechercher un avis ou un auteur…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Recherche" dir="auto" />
          </div>
          <Select value={f.source} onChange={set("source")} aria-label="Source">
            {SOURCE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
          <Select value={f.location_id} onChange={set("location_id")} aria-label="Établissement">
            <option value="">Tous les établissements</option>
            {locations.data?.map((l) => <option key={l.id} value={l.id}>{l.title} ({l.reviews})</option>)}
          </Select>
          <Select value={f.rating} onChange={set("rating")} aria-label="Note">
            <option value="">Toutes les notes</option>
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} étoile{n > 1 ? "s" : ""}</option>)}
          </Select>
          <Input type="date" value={f.start} onChange={set("start")} aria-label="Du" />
          <Input type="date" value={f.end} onChange={set("end")} aria-label="Au" />
          <div className="flex flex-wrap gap-2 sm:col-span-2 lg:col-span-4">
            <Button type="submit" size="sm">Rechercher</Button>
            <Button type="button" size="sm" variant="ghost" onClick={reset}>Réinitialiser</Button>
            {locations.isError && <span className="self-center text-xs text-neg">Filtre établissement indisponible : {errMsg(locations.error)}</span>}
          </div>
        </form>
      </Card>

      <Card className={reviews.isFetching ? "opacity-70" : ""}>
        {reviews.isLoading ? (
          <Spinner label="Chargement des avis…" />
        ) : reviews.isError ? (
          <div className="p-4"><ErrorBox message={errMsg(reviews.error)} /></div>
        ) : !reviews.data?.items.length ? (
          <EmptyState
            icon={<MessageSquareQuote className="h-5 w-5" />}
            title={hasFilters ? "Aucun avis ne correspond aux filtres" : "Aucun avis pour cette source"}
            desc={hasFilters
              ? "Élargissez la période ou réinitialisez les filtres pour retrouver vos avis."
              : f.source === "apify_google_maps"
                ? "Importez un CSV Apify autorisé via Data Sources pour afficher ces avis ici."
                : google?.connected
                  ? "Lancez une synchronisation depuis la page Connecteurs pour importer les avis de vos établissements."
                  : "Connectez votre compte Google Business Profile puis synchronisez vos établissements, ou importez un CSV Apify autorisé."}
            action={hasFilters
              ? <Button size="sm" variant="outline" onClick={reset}>Réinitialiser les filtres</Button>
              : <Button asChild size="sm"><Link to={f.source === "apify_google_maps" ? "/app/data-sources" : "/app/connectors"}>{f.source === "apify_google_maps" ? "Aller aux imports" : "Gérer la connexion Google"}</Link></Button>}
          />
        ) : (
          <>
            <ul className="divide-y divide-slate-100">
              {reviews.data.items.map((r) => <ReviewCard key={r.id} review={r} />)}
            </ul>
            <Pager page={page} pageSize={PAGE_SIZE} total={reviews.data.total} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
