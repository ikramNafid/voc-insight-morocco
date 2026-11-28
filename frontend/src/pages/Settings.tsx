import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorBox, Field, Input, PageHeader, Select, Spinner, Table, Tabs, Td, Th } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { get, patch, post, put } from "@/services/api";
import { errMsg, fmtDateTime } from "@/utils/format";
import { AnalysisForm, BrandForm, GeneralForm, saveSettings, settingsPayload, useCustomInit, useProfile, useSettings, type Profile, type SettingsData } from "./Forms";

interface Member { user_id: number; email: string; full_name: string; role: string; is_active: boolean; last_login: string | null }
const Ok = ({ m }: { m: boolean }) => (m ? <span className="text-sm text-pos">Enregistré ✓</span> : null);

function Members() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["members"], queryFn: () => get<Member[]>("/companies/members") });
  const [f, setF] = useState({ email: "", full_name: "", role: "analyst", password: "" });
  const add = useMutation({ mutationFn: () => post("/companies/members", f), onSuccess: () => { setF({ email: "", full_name: "", role: "analyst", password: "" }); qc.invalidateQueries({ queryKey: ["members"] }); } });
  const upd = useMutation({ mutationFn: (v: { id: number; role?: string; is_active?: boolean }) => patch(`/companies/members/${v.id}`, { role: v.role, is_active: v.is_active }), onSuccess: () => qc.invalidateQueries({ queryKey: ["members"] }) });
  const canManage = user?.role === "owner" || user?.role === "admin";
  return (
    <div className="space-y-5">
      <Card><CardHeader title="Utilisateurs de l'entreprise" />
        {q.isLoading ? <Spinner /> : <Table><thead><tr><Th>Nom</Th><Th>E-mail</Th><Th>Rôle</Th><Th>Dernière connexion</Th><Th>Statut</Th><Th /></tr></thead><tbody>{q.data?.map((m) => (
          <tr key={m.user_id}><Td>{m.full_name}</Td><Td>{m.email}</Td>
            <Td>{canManage && m.role !== "owner" && m.user_id !== user?.id ? <Select className="h-8 w-28 py-1" value={m.role} onChange={(e) => upd.mutate({ id: m.user_id, role: e.target.value })}><option value="analyst">Analyst</option>{user?.role === "owner" && <option value="admin">Admin</option>}</Select> : <Badge tone={m.role === "owner" ? "brand" : "gray"}>{m.role}</Badge>}</Td>
            <Td>{fmtDateTime(m.last_login)}</Td><Td><Badge tone={m.is_active ? "positive" : "negative"}>{m.is_active ? "Actif" : "Désactivé"}</Badge></Td>
            <Td>{canManage && m.role !== "owner" && m.user_id !== user?.id && <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: m.user_id, is_active: !m.is_active })}>{m.is_active ? "Désactiver" : "Réactiver"}</Button>}</Td></tr>))}</tbody></Table>}
        {upd.isError && <div className="p-4"><ErrorBox message={errMsg(upd.error)} /></div>}
      </Card>
      {canManage && <Card><CardHeader title="Ajouter un utilisateur" desc="Communiquez le mot de passe initial de manière sécurisée ; l'utilisateur pourra le modifier." />
        <form className="grid gap-3 p-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Field label="Nom complet"><Input required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field><Field label="E-mail"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Rôle"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="analyst">Analyst</option>{user?.role === "owner" && <option value="admin">Admin</option>}</Select></Field><Field label="Mot de passe initial"><Input type="password" required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          {add.isError && <div className="sm:col-span-2"><ErrorBox message={errMsg(add.error)} /></div>}<div className="sm:col-span-2"><Button type="submit" loading={add.isPending}>Ajouter</Button></div></form></Card>}
    </div>
  );
}

function Security() {
  const [f, setF] = useState({ current_password: "", new_password: "" });
  const m = useMutation({ mutationFn: () => post("/auth/change-password", f), onSuccess: () => setF({ current_password: "", new_password: "" }) });
  return (
    <Card className="max-w-md"><CardHeader title="Modifier le mot de passe" />
      <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
        {m.isError && <ErrorBox message={errMsg(m.error)} />}{m.isSuccess && <p className="text-sm text-pos">Mot de passe modifié.</p>}
        <Field label="Mot de passe actuel"><Input type="password" required value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} /></Field>
        <Field label="Nouveau mot de passe" hint="8 caractères minimum, lettres et chiffres"><Input type="password" required value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
        <Button type="submit" loading={m.isPending}>Mettre à jour</Button></form></Card>
  );
}

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const qc = useQueryClient();
  const canEdit = user?.role === "owner" || user?.role === "admin";
  const [tab, setTab] = useState("profile");
  const prof = useProfile();
  const sets = useSettings();
  const [p, setP] = useState<Profile | null>(null);
  const [s, setS] = useState<SettingsData | null>(null);
  const [custom, setCustom] = useCustomInit(sets.data);
  useEffect(() => { if (prof.data) setP(prof.data); }, [prof.data]);
  useEffect(() => { if (sets.data) setS(sets.data); }, [sets.data]);
  const saveP = useMutation({ mutationFn: () => put("/companies/profile", { ...p, has_logo: undefined }), onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }) });
  const saveS = useMutation({ mutationFn: () => saveSettings(settingsPayload(s!, custom, { notifications: s!.notifications })), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }) });
  if (!p || !s) return <Spinner />;
  const SaveBar = ({ m, onSave }: { m: { isPending: boolean; isError: boolean; isSuccess: boolean; error: unknown }; onSave: () => void }) => (
    <div className="mt-6 flex items-center gap-3">{canEdit ? <Button onClick={onSave} loading={m.isPending}>Enregistrer</Button> : <p className="text-sm text-slate-500">Lecture seule : réservé aux administrateurs.</p>}<Ok m={m.isSuccess} />{m.isError && <ErrorBox message={errMsg(m.error)} />}</div>
  );
  const notif = s.notifications || {};
  return (
    <>
      <PageHeader title="Paramètres" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "profile", label: "Profil" }, { id: "brand", label: "Identité de marque" }, { id: "analysis", label: "Analyses" }, { id: "users", label: "Utilisateurs" }, { id: "notifications", label: "Notifications" }, { id: "security", label: "Sécurité" }]} />
      {tab === "profile" && <Card className="p-6"><GeneralForm p={p} onChange={setP} /><SaveBar m={saveP} onSave={() => saveP.mutate()} /></Card>}
      {tab === "brand" && <Card className="p-6"><BrandForm p={p} onChange={setP} /><SaveBar m={saveP} onSave={() => saveP.mutate()} /></Card>}
      {tab === "analysis" && <Card className="p-6"><AnalysisForm s={s} onChange={setS} custom={custom} setCustom={setCustom} /><SaveBar m={saveS} onSave={() => saveS.mutate()} /></Card>}
      {tab === "users" && <Members />}
      {tab === "notifications" && <Card className="max-w-lg p-6"><p className="mb-3 text-sm text-slate-600">Choisissez les événements pour lesquels vous souhaitez être notifié dans l'application.</p>
        {[["analysis_done", "Analyse terminée"], ["alerts", "Alertes de satisfaction"], ["recommendations", "Nouvelles recommandations prioritaires"]].map(([k, l]) => <label key={k} className="flex items-center gap-2 py-1.5 text-sm"><input type="checkbox" checked={notif[k] !== false} onChange={(e) => setS({ ...s, notifications: { ...notif, [k]: e.target.checked } })} />{l}</label>)}
        <SaveBar m={saveS} onSave={() => saveS.mutate()} /></Card>}
      {tab === "security" && <div className="space-y-5"><Security /><Card className="max-w-md p-5"><Button variant="outline" onClick={logout}>Se déconnecter</Button></Card></div>}
    </>
  );
}
