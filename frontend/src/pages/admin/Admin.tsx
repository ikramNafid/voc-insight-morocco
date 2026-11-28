import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Button, Card, CardHeader, EmptyState, Input, PageHeader, Pager, Select, Spinner, Stat, statusTone, Table, Td, Th } from "@/components/ui";
import { get, patch, post } from "@/services/api";
import { fmtDate, fmtDateTime } from "@/utils/format";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;

export function AdminDashboard() {
  const { data, isLoading } = useQuery({ queryKey: ["a-dash"], queryFn: () => get<Any>("/admin/dashboard") });
  if (isLoading) return <Spinner />;
  const d = data;
  return (
    <>
      <PageHeader title="Vue d'ensemble" desc="Activité globale de la plateforme (métadonnées uniquement)." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Stat label="Entreprises" value={d.companies} /><Stat label="Actives" value={d.active_companies} tone="pos" /><Stat label="Utilisateurs" value={d.users} /><Stat label="Feedbacks traités" value={d.feedbacks.toLocaleString("fr-FR")} /><Stat label="Importations" value={d.imports} /><Stat label="Analyses" value={d.analyses} />
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Inscriptions (30 jours)" /><div className="h-60 p-3">{d.signups_30d.length ? <ResponsiveContainer><LineChart data={d.signups_30d}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" /><XAxis dataKey="date" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Line dataKey="count" name="Inscriptions" stroke="#3846D4" strokeWidth={2} /></LineChart></ResponsiveContainer> : <EmptyState title="Aucune inscription récente" />}</div></Card>
        <Card><CardHeader title="Répartition par secteur" /><div className="h-60 p-3"><ResponsiveContainer><BarChart data={d.sectors}><CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" vertical={false} /><XAxis dataKey="sector" tick={{ fontSize: 10 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="count" name="Entreprises" fill="#15183A" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></Card>
      </div>
      <Card className="mt-5"><CardHeader title="Inscriptions récentes" /><ul className="divide-y divide-slate-100">{d.recent_companies.map((c: Any) => <li key={c.id} className="flex justify-between px-5 py-3 text-sm"><Link className="font-medium text-brand hover:underline" to={`/admin/companies/${c.id}`}>{c.name}</Link><span className="text-slate-500">{fmtDate(c.created_at)}</span></li>)}</ul></Card>
    </>
  );
}

export function AdminCompanies() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [active, setActive] = useState("");
  const [page, setPage] = useState(1);
  const params = { q: q || undefined, active: active === "" ? undefined : active === "1", page, page_size: 20 };
  const { data, isLoading } = useQuery({ queryKey: ["a-comp", params], queryFn: () => get<Any>("/admin/companies", params) });
  const toggle = useMutation({ mutationFn: (v: { id: number; is_active: boolean }) => patch(`/admin/companies/${v.id}`, { is_active: v.is_active }), onSuccess: () => qc.invalidateQueries({ queryKey: ["a-comp"] }) });
  return (
    <>
      <PageHeader title="Entreprises" />
      <Card className="mb-4 flex flex-wrap gap-3 p-4"><Input className="max-w-xs" placeholder="Rechercher une entreprise…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Recherche" />
        <Select className="w-44" value={active} onChange={(e) => { setActive(e.target.value); setPage(1); }} aria-label="Statut"><option value="">Tous les statuts</option><option value="1">Actives</option><option value="0">Désactivées</option></Select></Card>
      <Card>{isLoading ? <Spinner /> : !data.items.length ? <EmptyState title="Aucune entreprise" /> : <>
        <Table><thead><tr><Th>Nom</Th><Th>Responsable</Th><Th>E-mail</Th><Th>Secteur</Th><Th>Inscription</Th><Th>Utilisateurs</Th><Th>Feedbacks</Th><Th>Statut</Th><Th /></tr></thead><tbody>{data.items.map((c: Any) => (
          <tr key={c.id}><Td><Link className="font-medium text-brand hover:underline" to={`/admin/companies/${c.id}`}>{c.name}</Link></Td><Td>{c.owner_name}</Td><Td>{c.owner_email}</Td><Td>{c.sector}</Td><Td>{fmtDate(c.created_at)}</Td><Td>{c.users}</Td><Td>{c.feedbacks}</Td>
            <Td><Badge tone={c.is_active ? "positive" : "negative"}>{c.is_active ? "Active" : "Désactivée"}</Badge></Td><Td><Button size="sm" variant="ghost" onClick={() => toggle.mutate({ id: c.id, is_active: !c.is_active })}>{c.is_active ? "Désactiver" : "Activer"}</Button></Td></tr>))}</tbody></Table>
        <Pager page={page} pageSize={20} total={data.total} onChange={setPage} /></>}</Card>
    </>
  );
}

export function AdminCompanyDetail() {
  const { id } = useParams();
  const { data: c, isLoading } = useQuery({ queryKey: ["a-comp1", id], queryFn: () => get<Any>(`/admin/companies/${id}`) });
  if (isLoading) return <Spinner />;
  return (
    <>
      <PageHeader title={c.name} desc={`${c.sector || "Secteur non renseigné"} · ${c.city || ""} ${c.country || ""}`} actions={<Badge tone={c.is_active ? "positive" : "negative"}>{c.is_active ? "Active" : "Désactivée"}</Badge>} />
      <p className="mb-5 rounded-md bg-brand-soft px-3 py-2 text-sm text-brand-dark">Par confidentialité, le contenu des feedbacks n'est pas accessible depuis l'espace administrateur. Cette consultation est journalisée.</p>
      <div className="grid grid-cols-3 gap-3"><Stat label="Utilisateurs" value={c.users} /><Stat label="Feedbacks" value={c.feedbacks} /><Stat label="Inscription" value={fmtDate(c.created_at)} /></div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Utilisateurs" /><Table><thead><tr><Th>Nom</Th><Th>Rôle</Th><Th>Dernière connexion</Th></tr></thead><tbody>{c.members.map((m: Any) => <tr key={m.user_id}><Td>{m.full_name}<br /><span className="text-xs text-slate-400">{m.email}</span></Td><Td><Badge>{m.role}</Badge></Td><Td>{fmtDateTime(m.last_login)}</Td></tr>)}</tbody></Table></Card>
        <Card><CardHeader title="Importations récentes" />{!c.imports.length ? <EmptyState title="Aucun import" /> : <Table><thead><tr><Th>Fichier</Th><Th>Importés</Th><Th>Statut</Th></tr></thead><tbody>{c.imports.map((j: Any) => <tr key={j.id}><Td>{j.filename}</Td><Td>{j.imported}</Td><Td><Badge tone={statusTone(j.status)}>{j.status}</Badge></Td></tr>)}</tbody></Table>}</Card>
        <Card><CardHeader title="Analyses" />{!c.analyses.length ? <EmptyState title="Aucune analyse" /> : <Table><thead><tr><Th>Début</Th><Th>Statut</Th><Th>Analysés</Th></tr></thead><tbody>{c.analyses.map((r: Any) => <tr key={r.id}><Td>{fmtDateTime(r.started_at)}</Td><Td><Badge tone={statusTone(r.status)}>{r.status}</Badge></Td><Td>{r.analyzed}</Td></tr>)}</tbody></Table>}</Card>
        <Card><CardHeader title="Connecteurs" />{!c.connectors.length ? <EmptyState title="Aucun connecteur actif" /> : <ul className="divide-y">{c.connectors.map((x: Any) => <li key={x.kind} className="flex justify-between px-5 py-3 text-sm">{x.kind}<Badge>{x.status}</Badge></li>)}</ul>}</Card>
        <Card><CardHeader title="Erreurs" />{!c.errors.length ? <EmptyState title="Aucune erreur" /> : <ul className="divide-y">{c.errors.map((e: Any, i: number) => <li key={i} className="px-5 py-3 text-sm"><p className="font-medium text-neg">{e.action}</p><p className="text-xs text-slate-500">{fmtDateTime(e.created_at)} · {JSON.stringify(e.detail)}</p></li>)}</ul>}</Card>
        <Card><CardHeader title="Activité récente" /><ul className="max-h-72 divide-y overflow-auto">{c.recent_activity.map((e: Any, i: number) => <li key={i} className="flex justify-between px-5 py-2.5 text-sm"><span>{e.action}</span><span className="text-xs text-slate-400">{fmtDateTime(e.created_at)}</span></li>)}</ul></Card>
      </div>
    </>
  );
}

export function AdminUsers() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading } = useQuery({ queryKey: ["a-users", q, page], queryFn: () => get<Any>("/admin/users", { q: q || undefined, page, page_size: 20 }) });
  const toggle = useMutation({ mutationFn: (v: { id: number; a: boolean }) => patch(`/admin/users/${v.id}`, undefined, { is_active: v.a }), onSuccess: () => qc.invalidateQueries({ queryKey: ["a-users"] }) });
  return (
    <>
      <PageHeader title="Utilisateurs" />
      <Card className="mb-4 p-4"><Input className="max-w-xs" placeholder="Nom ou e-mail…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Recherche" /></Card>
      <Card>{isLoading ? <Spinner /> : <><Table><thead><tr><Th>Nom</Th><Th>E-mail</Th><Th>Entreprise</Th><Th>Rôle</Th><Th>Dernière connexion</Th><Th>Statut</Th><Th /></tr></thead><tbody>{data.items.map((u: Any) => (
        <tr key={u.id}><Td>{u.full_name}</Td><Td>{u.email}</Td><Td>{u.company}</Td><Td><Badge>{u.role}</Badge></Td><Td>{fmtDateTime(u.last_login)}</Td><Td><Badge tone={u.is_active ? "positive" : "negative"}>{u.is_active ? "Actif" : "Désactivé"}</Badge></Td><Td><Button size="sm" variant="ghost" onClick={() => toggle.mutate({ id: u.id, a: !u.is_active })}>{u.is_active ? "Désactiver" : "Activer"}</Button></Td></tr>))}</tbody></Table>
        <Pager page={page} pageSize={20} total={data.total} onChange={setPage} /></>}</Card>
    </>
  );
}

export function AdminMonitoring() {
  const { data, isLoading } = useQuery({ queryKey: ["a-mon"], queryFn: () => get<Any>("/admin/monitoring"), refetchInterval: 15000 });
  if (isLoading) return <Spinner />;
  const t = data.tasks;
  return (
    <>
      <PageHeader title="Monitoring" desc="Rafraîchi toutes les 15 secondes." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Backend" value={data.backend.status.toUpperCase()} tone="pos" /><Stat label="PostgreSQL" value={data.database.status.toUpperCase()} tone={data.database.status === "ok" ? "pos" : "neg"} />
        <Stat label="Tâches en attente" value={t.pending} /><Stat label="Terminées" value={t.completed} tone="pos" /><Stat label="Échouées" value={t.failed} tone={t.failed ? "neg" : "neu"} />
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card><CardHeader title="Pipeline NLP" /><Table><thead><tr><Th>Module</Th><Th>Modèle</Th><Th>Statut</Th><Th>Poids</Th></tr></thead><tbody>{data.nlp.map((m: Any) => <tr key={m.task}><Td>{m.task}</Td><Td className="text-xs">{m.name} v{m.version}</Td><Td><Badge tone={statusTone(m.status)}>{m.status}</Badge></Td><Td>{m.weights_present ? "présents" : "—"}{m.error && <p className="text-xs text-neg">{m.error}</p>}</Td></tr>)}</tbody></Table></Card>
        <Card><CardHeader title="Connecteurs" />{!data.connectors.length ? <EmptyState title="Aucun connecteur connecté" desc="Aucune entreprise n'a de connecteur actif." /> : <ul className="divide-y">{data.connectors.map((c: Any) => <li key={c.kind} className="flex justify-between px-5 py-3 text-sm">{c.kind}<Badge>{c.connected_companies} entreprise(s)</Badge></li>)}</ul>}</Card>
        <Card className="lg:col-span-2"><CardHeader title="Erreurs récentes (7 jours)" />{!data.recent_errors.length ? <EmptyState title="Aucune erreur" /> : <ul className="divide-y">{data.recent_errors.map((e: Any, i: number) => <li key={i} className="px-5 py-3 text-sm"><span className="font-medium text-neg">{e.action}</span> <span className="text-xs text-slate-400">{fmtDateTime(e.created_at)}</span><p className="text-xs text-slate-500">{JSON.stringify(e.detail)}</p></li>)}</ul>}</Card>
      </div>
    </>
  );
}

export function AdminModels() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["a-models"], queryFn: () => get<Any[]>("/admin/models") });
  const reload = useMutation({ mutationFn: () => post("/admin/models/reload"), onSuccess: () => qc.invalidateQueries({ queryKey: ["a-models"] }) });
  return (
    <>
      <PageHeader title="Modèles" desc="Versions de modèles enregistrées. Déposez vos poids dans backend/app/nlp/weights/ puis rechargez (voir docs/NLP.md)." actions={<Button variant="outline" loading={reload.isPending} onClick={() => reload.mutate()}>Recharger les poids</Button>} />
      <Card>{isLoading ? <Spinner /> : <Table><thead><tr><Th>Tâche</Th><Th>Modèle</Th><Th>Version</Th><Th>Statut</Th><Th>Métriques</Th><Th>Chemin des poids</Th><Th>Entraîné le</Th></tr></thead><tbody>{data!.map((m) => (
        <tr key={m.id}><Td>{m.task}</Td><Td>{m.name}</Td><Td>{m.version}</Td><Td><Badge tone={statusTone(m.status)}>{m.status}</Badge></Td><Td className="text-xs">{m.metrics ? JSON.stringify(m.metrics) : "—"}</Td><Td className="max-w-[240px] truncate text-xs text-slate-500" title={m.weights_path}>{m.weights_path}</Td><Td>{fmtDate(m.trained_at)}</Td></tr>))}</tbody></Table>}</Card>
    </>
  );
}

export function AdminAudit() {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading } = useQuery({ queryKey: ["a-audit", action, page], queryFn: () => get<Any>("/admin/audit-logs", { action: action || undefined, page, page_size: 50 }) });
  return (
    <>
      <PageHeader title="Logs & audit" />
      <Card className="mb-4 p-4"><Select className="max-w-xs" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} aria-label="Catégorie"><option value="">Toutes les actions</option>{["auth.", "company.", "import.", "analysis.", "admin.", "connector."].map((a) => <option key={a} value={a}>{a}*</option>)}</Select></Card>
      <Card>{isLoading ? <Spinner /> : <><Table><thead><tr><Th>Date</Th><Th>Action</Th><Th>Utilisateur</Th><Th>Entreprise</Th><Th>Détail</Th></tr></thead><tbody>{data.items.map((l: Any) => <tr key={l.id}><Td className="whitespace-nowrap">{fmtDateTime(l.created_at)}</Td><Td><Badge tone={l.action.includes("failed") ? "negative" : "gray"}>{l.action}</Badge></Td><Td>{l.user_id ?? "—"}</Td><Td>{l.company_id ?? "—"}</Td><Td className="max-w-[360px] truncate text-xs text-slate-500" title={JSON.stringify(l.detail)}>{JSON.stringify(l.detail)}</Td></tr>)}</tbody></Table>
        <Pager page={page} pageSize={50} total={data.total} onChange={setPage} /></>}</Card>
    </>
  );
}
