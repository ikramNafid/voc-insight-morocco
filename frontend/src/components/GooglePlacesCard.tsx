import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Flag, MapPin, Search, Star } from "lucide-react";
import { useState } from "react";
import { GoogleLogo } from "@/components/GoogleLogo";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Spinner } from "@/components/ui";
import { get, post } from "@/services/api";
import type { GooglePlaceDetails, GooglePlaceResult, GooglePlaceReview, GooglePlacesStatus } from "@/types";
import { cn } from "@/utils/cn";
import { errMsg, fmtDate, isArabic } from "@/utils/format";

type SearchResponse = { results: GooglePlaceResult[]; count: number };
type DetailsResponse = { place: GooglePlaceDetails };
type ConsultResponse = { place: GooglePlaceDetails; storage: string; message: string };

function Stars({ value, count }: { value: number | null; count?: number | null }) {
  if (value == null) return <span className="text-xs text-slate-400">Note indisponible</span>;
  const rounded = Math.round(value);
  return (
    <span className="inline-flex items-center gap-1 text-xs text-slate-600" aria-label={`Note ${value} sur 5`}>
      <span className="inline-flex items-center gap-0.5">
        {[1, 2, 3, 4, 5].map((n) => (
          <Star key={n} className={n <= rounded ? "h-3.5 w-3.5 fill-amber-400 text-amber-400" : "h-3.5 w-3.5 text-slate-200"} />
        ))}
      </span>
      <span className="tabular-nums">{value.toFixed(1)}</span>
      {typeof count === "number" && <span className="text-slate-400">({count})</span>}
    </span>
  );
}

function GoogleAttribution({ compact = false }: { compact?: boolean }) {
  return (
    <div className={cn("flex items-center gap-1.5 text-[11px] text-slate-500", compact ? "" : "mt-2")}>
      <GoogleLogo className="h-3.5 w-3.5" />
      <span>Informations fournies par Google Maps</span>
    </div>
  );
}

function ReviewCard({ review }: { review: GooglePlaceReview }) {
  const author = review.author_name?.trim() || "Auteur Google";
  const initial = author.charAt(0).toUpperCase();
  const text = review.text?.trim();
  return (
    <li className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {review.author_photo_uri ? (
            <img src={review.author_photo_uri} alt="" className="h-9 w-9 rounded-full object-cover" referrerPolicy="no-referrer" />
          ) : (
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand-soft text-xs font-semibold text-brand-dark">{initial}</div>
          )}
          <div className="min-w-0">
            {review.author_uri ? (
              <a href={review.author_uri} target="_blank" rel="noreferrer" className="truncate font-medium text-ink hover:underline">
                {author}
              </a>
            ) : (
              <p className="truncate font-medium text-ink">{author}</p>
            )}
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Stars value={review.rating} />
              <span>{review.relative_publish_time || (review.publish_time ? fmtDate(review.publish_time) : "Date indisponible")}</span>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {review.google_maps_uri && (
            <a href={review.google_maps_uri} target="_blank" rel="noreferrer" className="text-xs text-brand hover:underline">Voir sur Google</a>
          )}
          {review.flag_content_uri && (
            <a href={review.flag_content_uri} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-700" title="Signaler comme inapproprié sur Google">
              <Flag className="h-3 w-3" />Signaler
            </a>
          )}
        </div>
      </div>
      {text ? (
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-700" dir={isArabic(text) ? "rtl" : "ltr"}>{text}</p>
      ) : (
        <p className="mt-3 text-sm italic text-slate-400">Avis sans commentaire textuel.</p>
      )}
    </li>
  );
}

export function GooglePlacesCard() {
  const qc = useQueryClient();
  const [query, setQuery] = useState("");
  const [city, setCity] = useState("");
  const [selectedPlaceId, setSelectedPlaceId] = useState<string | null>(null);
  const [consulted, setConsulted] = useState<GooglePlaceDetails | null>(null);
  const [consultMsg, setConsultMsg] = useState<string | null>(null);

  const status = useQuery({
    queryKey: ["google-places-status"],
    queryFn: () => get<GooglePlacesStatus>("/connectors/google_places/status"),
  });

  const search = useMutation({
    mutationFn: (body: { query: string; city?: string }) => post<SearchResponse>("/connectors/google_places/search", body),
    onSuccess: () => {
      setConsulted(null);
      setConsultMsg(null);
    },
  });

  const details = useQuery({
    queryKey: ["google-places-details", selectedPlaceId],
    enabled: !!selectedPlaceId && !!status.data?.configured,
    queryFn: () => get<DetailsResponse>(`/connectors/google_places/${selectedPlaceId}`),
  });

  const consult = useMutation({
    mutationFn: (placeId: string) => post<ConsultResponse>(`/connectors/google_places/${placeId}/import-reviews`),
    onSuccess: (data) => {
      setConsulted(data.place);
      setConsultMsg(data.message);
      qc.invalidateQueries({ queryKey: ["google-places-status"] });
    },
  });

  const s = status.data;
  const results = search.data?.results ?? [];
  const activePlace = consulted || details.data?.place || null;

  return (
    <Card className="mt-4 overflow-hidden">
      <div className="border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white px-5 py-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white shadow-sm">
              <GoogleLogo className="h-7 w-7" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-display text-lg font-semibold text-ink">Google Maps – Places API</h2>
                <Badge tone={s?.configured ? "pos" : "warn"}>{s?.configured ? "Configuré" : "Non configuré"}</Badge>
                <Badge tone="gray">Clé API</Badge>
              </div>
              <p className="mt-0.5 text-sm text-slate-500">
                Recherchez des établissements publics sur Google Maps et consultez jusqu'à 5 avis disponibles. Aucun OAuth, aucune donnée d'avis stockée durablement.
              </p>
            </div>
          </div>
          <GoogleAttribution compact />
        </div>
      </div>

      <div className="space-y-5 p-5">
        {status.isLoading ? (
          <Spinner />
        ) : status.isError ? (
          <ErrorBox message={errMsg(status.error)} />
        ) : !s?.configured ? (
          <div className="space-y-3">
            <div className="flex items-start gap-3 rounded-lg border border-warn/30 bg-warn-soft px-4 py-3 text-sm text-warn">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p className="font-medium">Places API non configurée côté serveur</p>
                <p className="mt-0.5">Ajoutez <code>GOOGLE_MAPS_API_KEY</code> dans <code>.env</code> puis recréez le backend : <code>docker compose up -d --force-recreate backend</code>. La clé API reste côté serveur et n'est jamais exposée au frontend.</p>
              </div>
            </div>
          </div>
        ) : (
          <>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
              <p className="text-sm font-medium text-ink">Rechercher un établissement public</p>
              <p className="mt-1 text-xs text-slate-500">La recherche utilise Google Places API (New). Les résultats et avis sont fournis par Google.</p>
              <form
                className="mt-3 grid gap-3 sm:grid-cols-[1fr_220px_auto]"
                onSubmit={(e) => {
                  e.preventDefault();
                  setSelectedPlaceId(null);
                  setConsulted(null);
                  setConsultMsg(null);
                  search.mutate({ query: query.trim(), city: city.trim() || undefined });
                }}
              >
                <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Nom ou catégorie (ex. restaurant, hôtel…)" aria-label="Nom ou catégorie" />
                <Input value={city} onChange={(e) => setCity(e.target.value)} placeholder="Ville (ex. Oujda)" aria-label="Ville" />
                <Button type="submit" loading={search.isPending} disabled={!query.trim()}>
                  <Search className="h-4 w-4" />Rechercher
                </Button>
              </form>
              {search.isError && <div className="mt-3"><ErrorBox message={errMsg(search.error)} /></div>}
            </div>

            {search.data && (
              <section className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="font-semibold text-ink">Résultats</h3>
                  <span className="text-xs text-slate-500">{results.length} établissement(s)</span>
                </div>
                {!results.length ? (
                  <EmptyState title="Aucun établissement trouvé" desc="Essayez un autre nom, une autre catégorie ou une autre ville." />
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {results.map((p) => (
                      <button
                        key={p.place_id}
                        type="button"
                        onClick={() => { setSelectedPlaceId(p.place_id); setConsulted(null); setConsultMsg(null); }}
                        className={cn(
                          "rounded-lg border p-4 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
                          selectedPlaceId === p.place_id ? "border-brand bg-brand-soft/40" : "border-slate-200 bg-white hover:border-brand/40 hover:bg-slate-50"
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate font-medium text-ink">{p.name || "Établissement sans nom"}</p>
                            <p className="mt-0.5 text-xs text-slate-500">{p.address || "Adresse indisponible"}</p>
                          </div>
                          <MapPin className={cn("h-4 w-4 shrink-0", selectedPlaceId === p.place_id ? "text-brand" : "text-slate-300")} />
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <Stars value={p.rating} count={p.user_rating_count} />
                          {p.google_maps_uri && (
                            <a href={p.google_maps_uri} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="inline-flex items-center gap-1 text-xs text-brand hover:underline">
                              Google Maps <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
                <GoogleAttribution />
              </section>
            )}

            {selectedPlaceId && (
              <section className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-ink">Avis disponibles (consultation en direct)</h3>
                    <p className="mt-0.5 text-sm text-slate-500">
                      Places API renvoie jusqu'à 5 avis. Les avis sont consultés en direct depuis Google et ne sont pas stockés durablement dans VoC Insight.
                    </p>
                  </div>
                  <Button onClick={() => consult.mutate(selectedPlaceId)} loading={consult.isPending} disabled={!selectedPlaceId}>
                    Consulter les avis
                  </Button>
                </div>

                {details.isLoading && <div className="mt-3"><Spinner label="Chargement de l'établissement…" /></div>}
                {details.isError && <div className="mt-3"><ErrorBox message={errMsg(details.error)} /></div>}
                {consult.isError && <div className="mt-3"><ErrorBox message={errMsg(consult.error)} /></div>}
                {consultMsg && <div className="mt-3 rounded-md border border-pos/30 bg-pos-soft px-3 py-2 text-sm text-pos">{consultMsg}</div>}

                {activePlace && (
                  <div className="mt-4 space-y-3">
                    <div className="rounded-lg bg-slate-50 px-4 py-3">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <p className="font-medium text-ink">{activePlace.name || "Établissement"}</p>
                          <p className="text-sm text-slate-500">{activePlace.address || "Adresse indisponible"}</p>
                          <div className="mt-1"><Stars value={activePlace.rating} count={activePlace.user_rating_count} /></div>
                        </div>
                        {activePlace.google_maps_uri && (
                          <a href={activePlace.google_maps_uri} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-brand hover:underline">
                            Voir sur Google Maps <ExternalLink className="h-4 w-4" />
                          </a>
                        )}
                      </div>
                    </div>

                    {activePlace.reviews.length ? (
                      <ul className="space-y-3">
                        {activePlace.reviews.map((r, i) => <ReviewCard key={r.review_name || `${r.author_name}-${r.publish_time}-${i}`} review={r} />)}
                      </ul>
                    ) : (
                      <EmptyState title="Aucun avis disponible" desc="Google n'a pas renvoyé d'avis pour cet établissement, ou les avis ne sont pas disponibles via Places API." />
                    )}

                    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-[11px] text-slate-500">
                      <GoogleAttribution compact />
                      <p className="mt-1">Les avis sont affichés avec attribution auteur lorsqu'elle est fournie par Google. Données consultées en direct, non stockées durablement. Maximum 5 avis par établissement via Places API.</p>
                    </div>
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
