import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Download, Search } from "lucide-react";
import { useState } from "react";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Modal,
  PageHeader,
  Pager,
  Select,
  SentimentBadge,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { downloadCsv, get } from "@/services/api";
import type { AspectRow, FeedbackRow } from "@/types";
import { fmtDate, isArabic, LANG_LABEL, SOURCE_LABEL } from "@/utils/format";

export default function FeedbackExplorer() {
  const [f, setF] = useState({
    q: "",
    sentiment: "",
    aspect: "",
    language: "",
    source: "",
    start: "",
    end: "",
  });

  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("date");
  const [order, setOrder] = useState("desc");
  const [sel, setSel] = useState<FeedbackRow | null>(null);

  const params = {
    ...Object.fromEntries(
      Object.entries(f)
        .filter(([, v]) => v)
        .map(([k, v]) => [
          k,
          k === "end" ? v + "T23:59:59Z" : k === "start" ? v + "T00:00:00Z" : v,
        ]),
    ),
    sort,
    order,
    page,
    page_size: 20,
  };

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["fb", params],
    queryFn: () =>
      get<{ total: number; items: FeedbackRow[] }>("/feedbacks", params),
    placeholderData: (p) => p,
  });

  const aspects = useQuery({
    queryKey: ["aspects", {}],
    queryFn: () => get<AspectRow[]>("/dashboard/aspects"),
  });

  const setFilter =
    (k: string) =>
    (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
      setF({ ...f, [k]: e.target.value });
      setPage(1);
    };

  const toggleSort = (s: string) => {
    if (sort === s) {
      setOrder(order === "desc" ? "asc" : "desc");
    } else {
      setSort(s);
      setOrder("desc");
    }
  };

  const resetFilters = () => {
    setF({
      q: "",
      sentiment: "",
      aspect: "",
      language: "",
      source: "",
      start: "",
      end: "",
    });
    setQ("");
    setPage(1);
  };

  const SortIcon = ({ s }: { s: string }) =>
    sort === s ? (
      order === "desc" ? (
        <ArrowDown className="inline h-3 w-3" />
      ) : (
        <ArrowUp className="inline h-3 w-3" />
      )
    ) : null;

  return (
    <>
      <PageHeader
        title="Avis clients"
        desc="Consultez et explorez les avis de vos clients, leurs sentiments et les aspects identifiés."
        actions={
          <Button
            variant="outline"
            onClick={() =>
              downloadCsv(
                Object.fromEntries(
                  Object.entries(params)
                    .filter(
                      ([k]) =>
                        !["sort", "order", "page", "page_size"].includes(k),
                    )
                    .map(([k, v]) => [k, String(v)]),
                ),
              )
            }
          >
            <Download className="h-4 w-4" />
            Exporter en CSV
          </Button>
        }
      />

      {/* Filtres */}
      <Card className="mb-4 p-4">
        <form
          className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            setF({ ...f, q });
            setPage(1);
          }}
        >
          <div className="relative sm:col-span-2">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <Input
              className="pl-9"
              placeholder="Rechercher dans les avis..."
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Rechercher dans les avis"
              dir="auto"
            />
          </div>

          <Select
            value={f.sentiment}
            onChange={setFilter("sentiment")}
            aria-label="Filtrer par sentiment"
          >
            <option value="">Tous les sentiments</option>
            <option value="positive">Positif</option>
            <option value="negative">Négatif</option>
            <option value="neutral">Neutre</option>
          </Select>

          <Select
            value={f.aspect}
            onChange={setFilter("aspect")}
            aria-label="Filtrer par aspect"
          >
            <option value="">Tous les aspects</option>
            {aspects.data?.map((a) => (
              <option key={a.aspect} value={a.aspect}>
                {a.aspect}
              </option>
            ))}
          </Select>

          <Select
            value={f.language}
            onChange={setFilter("language")}
            aria-label="Filtrer par langue"
          >
            <option value="">Toutes les langues</option>
            {Object.entries(LANG_LABEL).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>

          <Select
            value={f.source}
            onChange={setFilter("source")}
            aria-label="Filtrer par source"
          >
            <option value="">Toutes les sources</option>
            {Object.entries(SOURCE_LABEL).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Date de début
            </label>
            <Input
              type="date"
              value={f.start}
              onChange={setFilter("start")}
              aria-label="Date de début"
              max={f.end || undefined}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Date de fin
            </label>
            <Input
              type="date"
              value={f.end}
              onChange={setFilter("end")}
              aria-label="Date de fin"
              min={f.start || undefined}
            />
          </div>

          <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-4">
            <Button type="submit" size="sm">
              <Search className="h-4 w-4" />
              Rechercher
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={resetFilters}
            >
              Réinitialiser
            </Button>
          </div>
        </form>
      </Card>

      {/* Résultats */}
      <Card className={isFetching ? "opacity-70" : ""}>
        {isLoading ? (
          <Spinner />
        ) : !data?.items.length ? (
          <EmptyState
            title="Aucun avis trouvé"
            desc="Aucun avis ne correspond à vos critères. Modifiez vos filtres ou importez des données depuis vos sources de données."
          />
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
              <p className="text-sm font-medium text-slate-700">
                {data.total} {data.total > 1 ? "avis trouvés" : "avis trouvé"}
              </p>
              <p className="text-xs text-slate-500">
                Tri : {sort === "date" ? "Date" : "Confiance"} (
                {order === "desc" ? "décroissant" : "croissant"})
              </p>
            </div>

            <div className="overflow-x-auto">
              <Table>
                <thead>
                  <tr>
                    <Th>Avis</Th>
                    <Th>
                      <button type="button" onClick={() => toggleSort("date")}>
                        Date <SortIcon s="date" />
                      </button>
                    </Th>
                    <Th>Source</Th>
                    <Th>Langue</Th>
                    <Th>Sentiment</Th>
                    <Th>
                      <button
                        type="button"
                        onClick={() => toggleSort("confidence")}
                      >
                        Confiance <SortIcon s="confidence" />
                      </button>
                    </Th>
                    <Th>Aspects identifiés</Th>
                    <Th>Statut</Th>
                  </tr>
                </thead>

                <tbody>
                  {data.items.map((r) => (
                    <tr
                      key={r.id}
                      className="cursor-pointer hover:bg-slate-50"
                      onClick={() => setSel(r)}
                    >
                      <Td className="max-w-[360px]">
                        <p className="line-clamp-2" dir="auto">
                          {r.text}
                        </p>
                      </Td>

                      <Td className="whitespace-nowrap">{fmtDate(r.date)}</Td>

                      <Td>{SOURCE_LABEL[r.source] || r.source}</Td>

                      <Td>
                        {r.language
                          ? LANG_LABEL[r.language] || r.language
                          : "—"}
                      </Td>

                      <Td>
                        <SentimentBadge s={r.sentiment} />
                      </Td>

                      <Td className="tabular-nums">
                        {r.confidence != null
                          ? `${Math.round(r.confidence * 100)} %`
                          : "—"}
                      </Td>

                      <Td>
                        <div className="flex max-w-[220px] flex-wrap gap-1">
                          {r.aspects.map((a) => (
                            <Badge key={a.aspect} tone={a.sentiment}>
                              {a.aspect}
                            </Badge>
                          ))}
                        </div>
                      </Td>

                      <Td>
                        <Badge
                          tone={
                            r.status === "analyzed"
                              ? "positive"
                              : r.status === "failed"
                                ? "negative"
                                : "warn"
                          }
                        >
                          {{
                            analyzed: "Analysé",
                            pending: "En attente",
                            failed: "Échec",
                          }[r.status] || r.status}
                        </Badge>
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </div>

            <Pager
              page={page}
              pageSize={20}
              total={data.total}
              onChange={setPage}
            />
          </>
        )}
      </Card>

      {/* Détail d'un avis */}
      {sel && (
        <Modal
          open
          onOpenChange={(o) => !o && setSel(null)}
          title="Détail de l'avis"
          wide
        >
          <div className="space-y-4 text-sm">
            <blockquote
              className="rounded-lg bg-slate-50 p-4 text-base leading-relaxed"
              dir="auto"
            >
              {sel.text}
            </blockquote>

            <div className="flex flex-wrap gap-2">
              <SentimentBadge s={sel.sentiment} />
              <Badge>
                {sel.language
                  ? LANG_LABEL[sel.language] || sel.language
                  : "Langue inconnue"}
              </Badge>
              <Badge>{SOURCE_LABEL[sel.source] || sel.source}</Badge>
              <Badge>{fmtDate(sel.date)}</Badge>
              {sel.rating != null && <Badge>Note : {sel.rating}</Badge>}
            </div>

            <div>
              <p className="mb-2 font-medium">Analyse des aspects</p>

              {sel.aspects.length ? (
                <ul className="space-y-1">
                  {sel.aspects.map((a) => (
                    <li
                      key={a.aspect}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2"
                    >
                      <span>
                        {a.aspect}
                        {a.evidence && (
                          <span
                            className="ml-2 text-xs text-slate-400"
                            dir="auto"
                          >
                            « {a.evidence} »
                          </span>
                        )}
                      </span>

                      <span className="flex items-center gap-2">
                        <SentimentBadge s={a.sentiment} />
                        <span className="text-xs tabular-nums text-slate-500">
                          {Math.round(a.confidence * 100)} %
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-slate-500">
                  Aucun aspect détecté pour cet avis.
                </p>
              )}
            </div>

            {sel.cleaned_text && (
              <div>
                <p className="mb-1 font-medium">Texte traité pour l'analyse</p>
                <p
                  className="rounded-md bg-slate-50 p-3 text-slate-600"
                  dir={isArabic(sel.cleaned_text) ? "rtl" : "ltr"}
                >
                  {sel.cleaned_text}
                </p>
              </div>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
