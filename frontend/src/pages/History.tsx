import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Spinner, statusTone, Table, Td, Th } from "@/components/ui";
import { get } from "@/services/api";
import type { AspectRow, ImportJob, Kpis, Reco, TrendPoint } from "@/types";
import { fmtDate, fmtDateTime } from "@/utils/format";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

interface Run { id: number; status: string; total: number; analyzed: number; failed: number; started_at: string; finished_at: string | null; model_versions: Record<string, string> | null; error: string | null }
interface Cmp { a: { kpis: Kpis; aspects: AspectRow[] }; b: { kpis: Kpis; aspects: AspectRow[] } }

export default function HistoryPage() {
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => get<Run[]>("/history") });
  const imports = useQuery({ queryKey: ["imports"], queryFn: () => get<ImportJob[]>("/import/history") });
  const recos = useQuery({ queryKey: ["recos-hist"], queryFn: () => get<Reco[]>("/recommendations", { history: true }) });
  const trends = useQuery({ queryKey: ["trends", "day", {}], queryFn: () => get<TrendPoint[]>("/dashboard/trends", { granularity: "day" }) });
  const [p, setP] = useState({ as: "", ae: "", bs: "", be: "" });
  const [go, setGo] = useState(false);
  const cmp = useQuery({ queryKey: ["cmp", p], enabled: go, queryFn: () => get<Cmp>("/dashboard/compare", { a_start: p.as + "T00:00:00Z", a_end: p.ae + "T23:59:59Z", b_start: p.bs + "T00:00:00Z", b_end: p.be + "T23:59:59Z" }) });
  const peaks = (() => { const t = trends.data || []; if (t.length < 5) return []; const mean = t.reduce((s, x) => s + x.negative, 0) / t.length; const sd = Math.sqrt(t.reduce((s, x) => s + (x.negative - mean) ** 2, 0) / t.length); return sd ? t.filter((x) => (x.negative - mean) / sd >= 2).slice(-5) : []; })();
  const ready = p.as && p.ae && p.bs && p.be;
  const sc = (k?: Kpis) => (k?.analyzed ? `${Math.round((k.negative / k.analyzed) * 100)} %` : "—");
  const cmpAspects = cmp.data ? Array.from(new Set([...cmp.data.a.aspects, ...cmp.data.b.aspects].map((x) => x.aspect))).map((n) => ({ name: n, A: cmp.data!.a.aspects.find((x) => x.aspect === n)?.score ?? 0, B: cmp.data!.b.aspects.find((x) => x.aspect === n)?.score ?? 0 })) : [];
  return (
    <>
      <PageHeader title="Analytics History" desc="Historique des analyses, comparaison de périodes et pics de feedbacks négatifs." />
      <Card className="mb-5">
        <CardHeader title="Comparer deux périodes" />
        <div className="space-y-4 p-5">
          <div className="grid gap-3 sm:grid-cols-4">
            <Field label="Période A — du"><Input type="date" value={p.as} onChange={(e) => { setP({ ...p, as: e.target.value }); setGo(false); }} /></Field><Field label="au"><Input type="date" value={p.ae} onChange={(e) => { setP({ ...p, ae: e.target.value }); setGo(false); }} /></Field>
            <Field label="Période B — du"><Input type="date" value={p.bs} onChange={(e) => { setP({ ...p, bs: e.target.value }); setGo(false); }} /></Field><Field label="au"><Input type="date" value={p.be} onChange={(e) => { setP({ ...p, be: e.target.value }); setGo(false); }} /></Field>
          </div>
          <Button disabled={!ready} onClick={() => setGo(true)}>Comparer</Button>
          {cmp.isLoading && <Spinner />}
          {cmp.data && (
            <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
              <Table><thead><tr><Th>Indicateur</Th><Th>Période A</Th><Th>Période B</Th></tr></thead><tbody>
                <tr><Td>Feedbacks analysés</Td><Td>{cmp.data.a.kpis.analyzed}</Td><Td>{cmp.data.b.kpis.analyzed}</Td></tr>
                <tr><Td>Score de satisfaction</Td><Td>{cmp.data.a.kpis.satisfaction_score ?? "—"}</Td><Td>{cmp.data.b.kpis.satisfaction_score ?? "—"}</Td></tr>
                <tr><Td>Part de négatifs</Td><Td>{sc(cmp.data.a.kpis)}</Td><Td>{sc(cmp.data.b.kpis)}</Td></tr></tbody></Table>
              <div className="h-56"><ResponsiveContainer><BarChart data={cmpAspects}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" vertical={false} /><XAxis dataKey="name" tick={{ fontSize: 10 }} /><YAxis domain={[0, 100]} tick={{ fontSize: 11 }} /><Tooltip /><Legend /><Bar dataKey="A" name="Période A" fill="#15183A" radius={[3, 3, 0, 0]} /><Bar dataKey="B" name="Période B" fill="#3846D4" radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer><p className="text-center text-xs text-slate-400">Score par aspect (0–100)</p></div>
            </div>
          )}
        </div>
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Pics de feedbacks négatifs" desc="Jours dont le nombre d'avis négatifs dépasse la moyenne de plus de 2 écarts-types" />
          {!peaks.length ? <EmptyState title="Aucun pic détecté" desc="Aucun jour ne sort statistiquement de la normale." /> : <ul className="divide-y divide-slate-100">{peaks.map((x) => <li key={x.date} className="flex justify-between px-5 py-3 text-sm"><span>{fmtDate(x.date)}</span><Badge tone="negative">{x.negative} avis négatifs</Badge></li>)}</ul>}</Card>
        <Card><CardHeader title="Historique des recommandations" />
          {!recos.data?.length ? <EmptyState title="Aucune recommandation" /> : <ul className="max-h-72 divide-y divide-slate-100 overflow-auto">{recos.data.map((r) => <li key={r.id} className="px-5 py-3 text-sm"><p>{r.problem}</p><p className="text-xs text-slate-400">{fmtDateTime(r.created_at)} · {r.priority}</p></li>)}</ul>}</Card>
      </div>
      <Card className="mt-5"><CardHeader title="Analyses exécutées" desc="Avec les versions de modèles utilisées pour chaque analyse" />
        {runs.isLoading ? <Spinner /> : !runs.data?.length ? <EmptyState title="Aucune analyse" /> : <Table><thead><tr><Th>#</Th><Th>Début</Th><Th>Statut</Th><Th>Analysés</Th><Th>Échecs</Th><Th>Modèles</Th></tr></thead><tbody>{runs.data.map((r) => <tr key={r.id}><Td>{r.id}</Td><Td>{fmtDateTime(r.started_at)}</Td><Td><Badge tone={statusTone(r.status)}>{{ completed: "Terminée", running: "En cours", failed: "Échec" }[r.status] || r.status}</Badge></Td><Td>{r.analyzed}/{r.total}</Td><Td>{r.failed}</Td>
          <Td className="text-xs text-slate-500">{r.model_versions && Object.entries(r.model_versions).filter(([k]) => k !== "topic_modeling").map(([k, v]) => <div key={k}>{k} : {v}</div>)}</Td></tr>)}</tbody></Table>}</Card>
      <Card className="mt-5"><CardHeader title="Historique des importations" />
        {!imports.data?.length ? <EmptyState title="Aucun import" /> : <Table><thead><tr><Th>Fichier</Th><Th>Date</Th><Th>Importés</Th><Th>Statut</Th></tr></thead><tbody>{imports.data.slice(0, 10).map((j) => <tr key={j.id}><Td>{j.filename}</Td><Td>{fmtDateTime(j.created_at)}</Td><Td>{j.imported}</Td><Td><Badge tone={statusTone(j.status)}>{j.status}</Badge></Td></tr>)}</tbody></Table>}</Card>
    </>
  );
}
