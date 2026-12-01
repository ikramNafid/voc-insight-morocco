import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Minus, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Button, Card, CardHeader, EmptyState, PageHeader, Select, Spinner, Stat } from "@/components/ui";
import { useRange, RANGES } from "@/hooks/useRange";
import { get } from "@/services/api";
import type { Alert, AspectEvo, AspectRow, Kpis, TrendPoint } from "@/types";
import { LANG_LABEL, SENT_COLOR, SENT_LABEL, SOURCE_LABEL } from "@/utils/format";

const tip = { contentStyle: { borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 } };

export default function Dashboard() {
  const { range, setRange, params } = useRange();
  const [gran, setGran] = useState("week");
  const k = useQuery({ queryKey: ["kpis", params], queryFn: () => get<Kpis>("/dashboard/kpis", params) });
  const sent = useQuery({ queryKey: ["sent", params], queryFn: () => get<{ sentiment: string; count: number }[]>("/dashboard/sentiments", params) });
  const trends = useQuery({ queryKey: ["trends", gran, params], queryFn: () => get<TrendPoint[]>("/dashboard/trends", { granularity: gran, ...params }) });
  const aspects = useQuery({ queryKey: ["aspects", params], queryFn: () => get<AspectRow[]>("/dashboard/aspects", params) });
  const evo = useQuery({ queryKey: ["evo", params], queryFn: () => get<AspectEvo[]>("/dashboard/aspects/evolution", params) });
  const langs = useQuery({ queryKey: ["langs", params], queryFn: () => get<{ language: string; count: number }[]>("/dashboard/languages", params) });
  const srcs = useQuery({ queryKey: ["srcs", params], queryFn: () => get<{ source: string; count: number }[]>("/dashboard/sources", params) });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: () => get<Alert[]>("/dashboard/alerts") });

  if (k.isLoading) return <Spinner />;
  const kp = k.data!;
  if (!kp.total) {
    return (<><PageHeader title="Tableau de bord" /><Card><EmptyState title="Aucun feedback pour l'instant" desc="Importez un fichier CSV, Excel, PDF ou Word pour lancer la première analyse." action={<Button asChild><Link to="/app/data-sources"><Upload className="h-4 w-4" />Importer des données</Link></Button>} /></Card></>);
  }
  const donut = (sent.data || []).map((s) => ({ name: SENT_LABEL[s.sentiment], key: s.sentiment, value: s.count }));
  const asp = (aspects.data || []).map((a) => ({ ...a, name: a.aspect }));
  return (
    <>
      <PageHeader title="Tableau de bord" desc="Indicateurs calculés à partir de vos feedbacks analysés."
        actions={<Select value={range} onChange={(e) => setRange(e.target.value)} className="w-52" aria-label="Période">{RANGES.map((r) => <option key={r.v} value={r.v}>{r.l}</option>)}</Select>} />

      {!!alerts.data?.length && (
        <div className="mb-5 space-y-2">
          {alerts.data.map((a, i) => (
            <div key={i} className="flex items-start gap-3 rounded-lg border border-warn/30 bg-warn-soft px-4 py-3 text-sm text-slate-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" /><div><p className="font-medium">{a.message}</p><p className="text-xs text-slate-500">Test statistique (z = {a.evidence.z}) · {a.evidence.recent_n} avis récents vs {a.evidence.baseline_n} de référence</p></div>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Total des feedbacks" value={kp.total.toLocaleString("fr-FR")} />
        <Stat label="Feedbacks analysés" value={kp.analyzed.toLocaleString("fr-FR")} sub={`${Math.round((kp.analyzed / kp.total) * 100)} % du total`} />
        <Stat label="Score de satisfaction" value={kp.satisfaction_score ?? "—"} sub="sur 100 (positifs − négatifs)" tone={kp.satisfaction_score == null ? "neu" : kp.satisfaction_score >= 55 ? "pos" : kp.satisfaction_score < 45 ? "neg" : "neu"} />
        <Stat label="Nouveaux (7 jours)" value={kp.new_feedbacks} />
        <Stat label="Positifs" value={kp.positive} tone="pos" sub={`${kp.analyzed ? Math.round((kp.positive / kp.analyzed) * 100) : 0} %`} />
        <Stat label="Négatifs" value={kp.negative} tone="neg" sub={`${kp.analyzed ? Math.round((kp.negative / kp.analyzed) * 100) : 0} %`} />
        <Stat label="Neutres" value={kp.neutral} tone="neu" sub={`${kp.analyzed ? Math.round((kp.neutral / kp.analyzed) * 100) : 0} %`} />
        <Stat label="Aspects identifiés" value={kp.aspects_identified} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Répartition des sentiments" />
          <div className="h-64 p-2"><ResponsiveContainer><PieChart><Pie data={donut} dataKey="value" nameKey="name" innerRadius={58} outerRadius={88} paddingAngle={2}>{donut.map((d) => <Cell key={d.key} fill={SENT_COLOR[d.key]} />)}</Pie><Tooltip {...tip} /><Legend iconType="circle" /></PieChart></ResponsiveContainer></div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Évolution des sentiments" action={<Select value={gran} onChange={(e) => setGran(e.target.value)} className="h-8 w-32 py-1 text-xs" aria-label="Granularité"><option value="day">Par jour</option><option value="week">Par semaine</option><option value="month">Par mois</option></Select>} />
          <div className="h-64 p-3">{trends.data?.length ? <ResponsiveContainer><LineChart data={trends.data}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" /><XAxis dataKey="date" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} allowDecimals={false} /><Tooltip {...tip} /><Legend iconType="circle" />
            <Line type="monotone" dataKey="positive" name="Positif" stroke={SENT_COLOR.positive} strokeWidth={2} dot={false} /><Line type="monotone" dataKey="negative" name="Négatif" stroke={SENT_COLOR.negative} strokeWidth={2} dot={false} /><Line type="monotone" dataKey="neutral" name="Neutre" stroke={SENT_COLOR.neutral} strokeWidth={2} dot={false} /></LineChart></ResponsiveContainer> : <EmptyState title="Pas assez de données" />}</div>
        </Card>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Analyse par aspect" desc="Mentions et sentiment associé" />
          <div className="h-72 p-3">{asp.length ? <ResponsiveContainer><BarChart data={asp} layout="vertical" margin={{ left: 20 }}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" horizontal={false} /><XAxis type="number" tick={{ fontSize: 11 }} allowDecimals={false} /><YAxis type="category" dataKey="name" width={130} tick={{ fontSize: 12 }} /><Tooltip {...tip} /><Legend iconType="circle" />
            <Bar dataKey="positive" name="Positif" stackId="a" fill={SENT_COLOR.positive} /><Bar dataKey="neutral" name="Neutre" stackId="a" fill={SENT_COLOR.neutral} /><Bar dataKey="negative" name="Négatif" stackId="a" fill={SENT_COLOR.negative} /></BarChart></ResponsiveContainer> : <EmptyState title="Aucun aspect détecté" />}</div>
        </Card>
        <Card>
          <CardHeader title="Évolution des aspects" desc="Première moitié vs seconde moitié de la période (score sur 100)" />
          <ul className="divide-y divide-slate-100">
            {evo.data?.map((e) => (
              <li key={e.aspect} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
                <div><p className="font-medium text-slate-800">{e.aspect}</p><p className="text-xs text-slate-500">{e.mentions} mentions</p></div>
                {e.trend === "insufficient_data" ? <Badge>Données insuffisantes</Badge> : (
                  <div className="flex items-center gap-2 tabular-nums"><span className="text-slate-400">{e.previous_score} → {e.current_score}</span>
                    {e.trend === "improving" ? <Badge tone="positive"><ArrowUpRight className="h-3 w-3" />+{e.delta}</Badge> : e.trend === "declining" ? <Badge tone="negative"><ArrowDownRight className="h-3 w-3" />{e.delta}</Badge> : <Badge><Minus className="h-3 w-3" />stable</Badge>}</div>)}
              </li>
            ))}
            {!evo.data?.length && <li><EmptyState title="Aucune donnée" /></li>}
          </ul>
        </Card>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Analyse linguistique" />
          <div className="h-56 p-3"><ResponsiveContainer><BarChart data={(langs.data || []).map((l) => ({ name: LANG_LABEL[l.language] || l.language, count: l.count }))}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" vertical={false} /><XAxis dataKey="name" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} allowDecimals={false} /><Tooltip {...tip} /><Bar dataKey="count" name="Feedbacks" fill="#3846D4" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></Card>
        <Card><CardHeader title="Sources des données" />
          <div className="h-56 p-3"><ResponsiveContainer><BarChart data={(srcs.data || []).map((l) => ({ name: SOURCE_LABEL[l.source] || l.source, count: l.count }))}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" vertical={false} /><XAxis dataKey="name" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} allowDecimals={false} /><Tooltip {...tip} /><Bar dataKey="count" name="Feedbacks" fill="#15183A" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></Card>
      </div>
    </>
  );
}
