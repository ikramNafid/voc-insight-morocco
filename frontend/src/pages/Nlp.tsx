import { useMutation, useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, PageHeader, SentimentBadge, Spinner, statusTone, Table, Td, Textarea, Th } from "@/components/ui";
import { get, post } from "@/services/api";
import type { ModelInfo, Topic } from "@/types";
import { errMsg, LANG_LABEL } from "@/utils/format";

interface Try { original: string; cleaned: string; normalized: string; language: string; language_confidence: number; sentiment: { label: string; confidence: number; scores: Record<string, number>; model: string; model_status: string }; aspects: { aspect: string; sentiment: string; confidence: number; evidence: string }[] }
const STATUS_FR: Record<string, string> = { baseline: "Baseline (non entraîné)", trained: "Modèle entraîné", fit_on_demand: "Ajusté sur vos données" };
const TASK_FR: Record<string, string> = { sentiment: "Sentiment", language_detection: "Détection de langue", absa: "Sentiment par aspect (ABSA)", topic_modeling: "Topic modeling" };
const EXAMPLES = ["Livraison lente, mais produit de très bonne qualité", "التوصيل بطيء ولكن المنتوج زوين", "Ghali bzaf w t2khir f livraison, walakin produit mzyan", "Great product but the price is expensive"];

export default function NlpPage() {
  const [text, setText] = useState(EXAMPLES[0]);
  const m = useMutation({ mutationFn: () => post<Try>("/analysis/try", { text }) });
  const models = useQuery({ queryKey: ["models"], queryFn: () => get<ModelInfo[]>("/analysis/models") });
  const topics = useQuery({ queryKey: ["topics"], queryFn: () => get<Topic[]>("/analysis/topics") });
  const r = m.data;
  return (
    <>
      <PageHeader title="Analyse NLP" desc="Testez le pipeline sur un texte, consultez l'état des modèles et les sujets récurrents de vos feedbacks." />
      <Card className="mb-5">
        <CardHeader title="Tester le pipeline" desc="Le texte n'est pas enregistré." />
        <div className="space-y-3 p-5">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} dir="auto" maxLength={3000} aria-label="Texte à analyser" />
          <div className="flex flex-wrap items-center gap-2"><Button onClick={() => m.mutate()} loading={m.isPending} disabled={!text.trim()}><Sparkles className="h-4 w-4" />Analyser</Button>
            {EXAMPLES.map((e) => <button key={e} className="max-w-[220px] truncate rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600 hover:bg-slate-200" dir="auto" onClick={() => setText(e)}>{e}</button>)}</div>
          {m.isError && <ErrorBox message={errMsg(m.error)} />}
          {r && (
            <div className="grid gap-4 border-t border-slate-100 pt-4 md:grid-cols-3">
              <div><p className="text-xs font-medium text-slate-500">Langue détectée</p><p className="mt-1 font-semibold">{LANG_LABEL[r.language] || r.language} <span className="text-xs font-normal text-slate-500">({Math.round(r.language_confidence * 100)} %)</span></p>
                <p className="mt-3 text-xs font-medium text-slate-500">Texte normalisé</p><p className="mt-1 break-words rounded-md bg-slate-50 p-2 text-sm" dir="auto">{r.normalized}</p></div>
              <div><p className="text-xs font-medium text-slate-500">Sentiment global</p><div className="mt-1 flex items-center gap-2"><SentimentBadge s={r.sentiment.label} /><span className="text-sm tabular-nums">{Math.round(r.sentiment.confidence * 100)} %</span></div>
                <div className="mt-3 space-y-1.5">{Object.entries(r.sentiment.scores).map(([k, v]) => <div key={k} className="flex items-center gap-2 text-xs"><span className="w-14 text-slate-500">{{ positive: "Positif", negative: "Négatif", neutral: "Neutre" }[k]}</span><div className="h-1.5 flex-1 rounded bg-slate-100"><div className="h-full rounded" style={{ width: `${v * 100}%`, background: { positive: "#16946B", negative: "#D43F5A", neutral: "#7A8499" }[k] }} /></div><span className="w-8 text-right tabular-nums">{Math.round(v * 100)}</span></div>)}</div>
                <p className="mt-3 text-[11px] text-slate-400">Modèle : {r.sentiment.model} ({r.sentiment.model_status})</p></div>
              <div><p className="text-xs font-medium text-slate-500">Aspects</p>{r.aspects.length ? <ul className="mt-1 space-y-1.5">{r.aspects.map((a) => <li key={a.aspect} className="flex items-center justify-between rounded-md border px-3 py-1.5 text-sm">{a.aspect}<SentimentBadge s={a.sentiment} /></li>)}</ul> : <p className="mt-1 text-sm text-slate-500">Aucun aspect détecté.</p>}</div>
            </div>
          )}
        </div>
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Modèles utilisés" desc="Statut réel de chaque module : aucun modèle n'est présenté comme entraîné s'il ne l'est pas." />
          {models.isLoading ? <Spinner /> : <Table><thead><tr><Th>Tâche</Th><Th>Modèle</Th><Th>Statut</Th></tr></thead><tbody>{models.data?.map((x) => <tr key={x.task}><Td>{TASK_FR[x.task]}</Td><Td className="text-xs">{x.name}<br /><span className="text-slate-400">v{x.version}</span></Td><Td><Badge tone={statusTone(x.status)}>{STATUS_FR[x.status] || x.status}</Badge></Td></tr>)}</tbody></Table>}</Card>
        <Card><CardHeader title="Sujets récurrents (topic modeling)" desc="Regroupement automatique des feedbacks par thème." />
          {topics.isLoading ? <Spinner /> : !topics.data?.length ? <EmptyState title="Pas encore de sujets" desc="Au moins 10 feedbacks analysés sont nécessaires." /> : (
            <ul className="divide-y divide-slate-100">{topics.data.map((t) => (
              <li key={t.id} className="px-5 py-3"><div className="flex items-center justify-between gap-3"><p className="font-medium" dir="auto">{t.label}</p><div className="flex gap-2"><Badge>{t.size} feedbacks</Badge>{t.negative_ratio != null && <Badge tone={t.negative_ratio >= 0.5 ? "negative" : t.negative_ratio >= 0.3 ? "warn" : "positive"}>{Math.round(t.negative_ratio * 100)} % négatifs</Badge>}</div></div>
                <p className="mt-1 text-xs text-slate-500" dir="auto">{t.keywords.join(" · ")}</p></li>
            ))}</ul>)}</Card>
      </div>
    </>
  );
}
