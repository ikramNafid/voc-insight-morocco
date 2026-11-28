import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Download, Search } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, EmptyState, Input, Modal, PageHeader, Pager, Select, SentimentBadge, Spinner, Table, Td, Th } from "@/components/ui";
import { downloadCsv, get } from "@/services/api";
import type { AspectRow, FeedbackRow } from "@/types";
import { fmtDate, isArabic, LANG_LABEL, SOURCE_LABEL } from "@/utils/format";

export default function FeedbackExplorer() {
  const [f, setF] = useState({ q: "", sentiment: "", aspect: "", language: "", source: "", start: "", end: "" });
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("date");
  const [order, setOrder] = useState("desc");
  const [sel, setSel] = useState<FeedbackRow | null>(null);
  const params = { ...Object.fromEntries(Object.entries(f).filter(([, v]) => v).map(([k, v]) => [k, k === "end" ? v + "T23:59:59Z" : k === "start" ? v + "T00:00:00Z" : v])), sort, order, page, page_size: 20 };
  const { data, isLoading, isFetching } = useQuery({ queryKey: ["fb", params], queryFn: () => get<{ total: number; items: FeedbackRow[] }>("/feedbacks", params), placeholderData: (p) => p });
  const aspects = useQuery({ queryKey: ["aspects", {}], queryFn: () => get<AspectRow[]>("/dashboard/aspects") });
  const set = (k: string) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => { setF({ ...f, [k]: e.target.value }); setPage(1); };
  const toggleSort = (s: string) => { if (sort === s) setOrder(order === "desc" ? "asc" : "desc"); else { setSort(s); setOrder("desc"); } };
  const SortIcon = ({ s }: { s: string }) => (sort === s ? order === "desc" ? <ArrowDown className="inline h-3 w-3" /> : <ArrowUp className="inline h-3 w-3" /> : null);

  return (
    <>
      <PageHeader title="Feedback Explorer" desc="Tous vos feedbacks, avec leur analyse." actions={<Button variant="outline" onClick={() => downloadCsv(Object.fromEntries(Object.entries(params).filter(([k]) => !["sort", "order", "page", "page_size"].includes(k)).map(([k, v]) => [k, String(v)])))}><Download className="h-4 w-4" />Exporter en CSV</Button>} />
      <Card className="mb-4 p-4">
        <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => { e.preventDefault(); setF({ ...f, q }); setPage(1); }}>
          <div className="relative sm:col-span-2"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><Input className="pl-9" placeholder="Rechercher dans le texte…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Recherche" dir="auto" /></div>
          <Select value={f.sentiment} onChange={set("sentiment")} aria-label="Sentiment"><option value="">Tous les sentiments</option><option value="positive">Positif</option><option value="negative">Négatif</option><option value="neutral">Neutre</option></Select>
          <Select value={f.aspect} onChange={set("aspect")} aria-label="Aspect"><option value="">Tous les aspects</option>{aspects.data?.map((a) => <option key={a.aspect}>{a.aspect}</option>)}</Select>
          <Select value={f.language} onChange={set("language")} aria-label="Langue"><option value="">Toutes les langues</option>{Object.entries(LANG_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <Select value={f.source} onChange={set("source")} aria-label="Source"><option value="">Toutes les sources</option>{Object.entries(SOURCE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <Input type="date" value={f.start} onChange={set("start")} aria-label="Du" /><Input type="date" value={f.end} onChange={set("end")} aria-label="Au" />
          <div className="flex gap-2 sm:col-span-2 lg:col-span-4"><Button type="submit" size="sm">Rechercher</Button><Button type="button" size="sm" variant="ghost" onClick={() => { setF({ q: "", sentiment: "", aspect: "", language: "", source: "", start: "", end: "" }); setQ(""); setPage(1); }}>Réinitialiser</Button></div>
        </form>
      </Card>
      <Card className={isFetching ? "opacity-70" : ""}>
        {isLoading ? <Spinner /> : !data?.items.length ? <EmptyState title="Aucun feedback" desc="Aucun résultat pour ces filtres. Importez des données depuis Data Sources." /> : (
          <>
            <Table>
              <thead><tr><Th>Texte</Th><Th><button onClick={() => toggleSort("date")}>Date <SortIcon s="date" /></button></Th><Th>Source</Th><Th>Langue</Th><Th>Sentiment</Th><Th><button onClick={() => toggleSort("confidence")}>Confiance <SortIcon s="confidence" /></button></Th><Th>Aspects</Th><Th>Statut</Th></tr></thead>
              <tbody>{data.items.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setSel(r)}>
                  <Td className="max-w-[360px]"><p className="line-clamp-2" dir="auto">{r.text}</p></Td><Td className="whitespace-nowrap">{fmtDate(r.date)}</Td><Td>{SOURCE_LABEL[r.source] || r.source}</Td><Td>{r.language ? LANG_LABEL[r.language] || r.language : "—"}</Td>
                  <Td><SentimentBadge s={r.sentiment} /></Td><Td className="tabular-nums">{r.confidence != null ? `${Math.round(r.confidence * 100)} %` : "—"}</Td>
                  <Td><div className="flex max-w-[220px] flex-wrap gap-1">{r.aspects.map((a) => <Badge key={a.aspect} tone={a.sentiment}>{a.aspect}</Badge>)}</div></Td>
                  <Td><Badge tone={r.status === "analyzed" ? "positive" : r.status === "failed" ? "negative" : "warn"}>{{ analyzed: "Analysé", pending: "En attente", failed: "Échec" }[r.status] || r.status}</Badge></Td>
                </tr>
              ))}</tbody>
            </Table>
            <Pager page={page} pageSize={20} total={data.total} onChange={setPage} />
          </>
        )}
      </Card>
      {sel && (
        <Modal open onOpenChange={(o) => !o && setSel(null)} title="Détail du feedback" wide>
          <div className="space-y-4 text-sm">
            <blockquote className="rounded-lg bg-slate-50 p-4 text-base leading-relaxed" dir="auto">{sel.text}</blockquote>
            <div className="flex flex-wrap gap-2"><SentimentBadge s={sel.sentiment} /><Badge>{sel.language ? LANG_LABEL[sel.language] : "Langue inconnue"}</Badge><Badge>{SOURCE_LABEL[sel.source]}</Badge><Badge>{fmtDate(sel.date)}</Badge>{sel.rating != null && <Badge>Note {sel.rating}</Badge>}</div>
            <div><p className="mb-1 font-medium">Sentiment par aspect</p>
              {sel.aspects.length ? <ul className="space-y-1">{sel.aspects.map((a) => <li key={a.aspect} className="flex items-center justify-between rounded-md border px-3 py-2"><span>{a.aspect}{a.evidence && <span className="ml-2 text-xs text-slate-400" dir="auto">« {a.evidence} »</span>}</span><span className="flex items-center gap-2"><SentimentBadge s={a.sentiment} /><span className="text-xs tabular-nums text-slate-500">{Math.round(a.confidence * 100)} %</span></span></li>)}</ul> : <p className="text-slate-500">Aucun aspect détecté.</p>}</div>
            {sel.cleaned_text && <div><p className="mb-1 font-medium">Texte normalisé (utilisé par le modèle)</p><p className="rounded-md bg-slate-50 p-3 text-slate-600" dir={isArabic(sel.cleaned_text) ? "rtl" : "ltr"}>{sel.cleaned_text}</p></div>}
          </div>
        </Modal>
      )}
    </>
  );
}
