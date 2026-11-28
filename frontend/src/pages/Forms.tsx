import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { CompanyLogo } from "@/components/CompanyLogo";
import { Button, ErrorBox, Field, Input, Textarea } from "@/components/ui";
import { api, get, put } from "@/services/api";
import { errMsg } from "@/utils/format";

export interface Profile { name: string; legal_name: string; sector: string; description: string; address: string; city: string; country: string; website: string; phone: string; email: string; brand_name: string; brand_description: string; brand_colors: { primary?: string; secondary?: string } | null; products: string[] | null; has_logo: boolean }
export interface SettingsData { aspects: { name: string; is_custom: boolean; is_active: boolean; keywords: string[] }[]; languages: string[]; default_period_days: number; alert_z: number; notifications: Record<string, boolean> }
export const LANGS = [["darija", "Darija"], ["arabizi", "Arabizi"], ["arabic", "Arabe"], ["french", "Français"], ["english", "Anglais"]];

export function useProfile() { return useQuery({ queryKey: ["profile"], queryFn: () => get<Profile>("/companies/profile") }); }
export function useSettings() { return useQuery({ queryKey: ["settings"], queryFn: () => get<SettingsData>("/companies/settings") }); }

export function GeneralForm({ p, onChange }: { p: Profile; onChange: (p: Profile) => void }) {
  const s = (k: keyof Profile) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange({ ...p, [k]: e.target.value });
  const v = (k: keyof Profile) => (p[k] as string) || "";
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Nom commercial"><Input value={v("name")} onChange={s("name")} /></Field><Field label="Nom légal"><Input value={v("legal_name")} onChange={s("legal_name")} /></Field>
      <Field label="Secteur d'activité"><Input value={v("sector")} onChange={s("sector")} /></Field><Field label="Site web"><Input type="url" placeholder="https://" value={v("website")} onChange={s("website")} /></Field>
      <div className="sm:col-span-2"><Field label="Description"><Textarea value={v("description")} onChange={s("description")} /></Field></div>
      <div className="sm:col-span-2"><Field label="Adresse"><Input value={v("address")} onChange={s("address")} /></Field></div>
      <Field label="Ville"><Input value={v("city")} onChange={s("city")} /></Field><Field label="Pays"><Input value={v("country")} onChange={s("country")} /></Field>
      <Field label="Téléphone"><Input value={v("phone")} onChange={s("phone")} /></Field><Field label="E-mail de contact"><Input type="email" value={v("email")} onChange={s("email")} /></Field>
    </div>
  );
}

export function BrandForm({ p, onChange }: { p: Profile; onChange: (p: Profile) => void }) {
  const qc = useQueryClient();
  const ref = useRef<HTMLInputElement>(null);
  const [prod, setProd] = useState("");
  const logo = useMutation({ mutationFn: async (f: File) => { const fd = new FormData(); fd.append("file", f); await api.post("/companies/logo", fd); }, onSuccess: () => { qc.removeQueries({ queryKey: ["logo"] }); qc.invalidateQueries({ queryKey: ["profile"] }); qc.invalidateQueries({ queryKey: ["logo"] }); } });
  const colors = p.brand_colors || {};
  const prods = p.products || [];
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Nom de marque"><Input value={p.brand_name || ""} onChange={(e) => onChange({ ...p, brand_name: e.target.value })} /></Field>
        <Field label="Logo" hint="PNG, JPG ou WebP · 2 Mo max">
          <div className="flex items-center gap-3"><CompanyLogo className="h-14 w-14 shrink-0 border border-slate-200" /><div className="min-w-0 flex-1"><Input ref={ref} type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) logo.mutate(f); }} />{logo.isPending && <span className="text-xs text-slate-500">Envoi en cours…</span>}{logo.isSuccess && <span className="text-xs text-pos">Logo enregistré ✓</span>}</div></div>
        </Field>
        <Field label="Couleur principale"><Input type="color" className="h-10 p-1" value={colors.primary || "#3846D4"} onChange={(e) => onChange({ ...p, brand_colors: { ...colors, primary: e.target.value } })} /></Field>
        <Field label="Couleur secondaire"><Input type="color" className="h-10 p-1" value={colors.secondary || "#15183A"} onChange={(e) => onChange({ ...p, brand_colors: { ...colors, secondary: e.target.value } })} /></Field>
        <div className="sm:col-span-2"><Field label="Description de la marque"><Textarea value={p.brand_description || ""} onChange={(e) => onChange({ ...p, brand_description: e.target.value })} /></Field></div>
      </div>
      {logo.isError && <ErrorBox message={errMsg(logo.error)} />}
      <div><p className="mb-1.5 text-sm font-medium text-slate-700">Produits et services principaux</p>
        <div className="mb-2 flex flex-wrap gap-2">{prods.map((x) => <span key={x} className="inline-flex items-center gap-1 rounded-full bg-brand-soft px-3 py-1 text-sm text-brand-dark">{x}<button aria-label={`Retirer ${x}`} onClick={() => onChange({ ...p, products: prods.filter((y) => y !== x) })}><X className="h-3 w-3" /></button></span>)}</div>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (prod.trim()) { onChange({ ...p, products: [...prods, prod.trim()] }); setProd(""); } }}><Input value={prod} onChange={(e) => setProd(e.target.value)} placeholder="Ajouter un produit ou service" /><Button type="submit" variant="outline"><Plus className="h-4 w-4" /></Button></form></div>
    </div>
  );
}

export function AnalysisForm({ s, onChange, custom, setCustom }: { s: SettingsData; onChange: (s: SettingsData) => void; custom: { name: string; keywords: string }[]; setCustom: (c: { name: string; keywords: string }[]) => void }) {
  const toggleAspect = (n: string) => onChange({ ...s, aspects: s.aspects.map((a) => (a.name === n ? { ...a, is_active: !a.is_active } : a)) });
  const toggleLang = (l: string) => onChange({ ...s, languages: s.languages.includes(l) ? s.languages.filter((x) => x !== l) : [...s.languages, l] });
  return (
    <div className="space-y-6">
      <div><p className="mb-2 text-sm font-medium">Aspects à surveiller</p><div className="flex flex-wrap gap-2">{s.aspects.map((a) => <label key={a.name} className={`cursor-pointer rounded-full border px-3 py-1.5 text-sm ${a.is_active ? "border-brand bg-brand-soft text-brand-dark" : "border-slate-300 text-slate-500"}`}><input type="checkbox" className="sr-only" checked={a.is_active} onChange={() => toggleAspect(a.name)} />{a.name}{a.is_custom && " · perso"}</label>)}</div></div>
      <div><p className="mb-2 text-sm font-medium">Aspects personnalisés</p><p className="mb-2 text-xs text-slate-500">Nom de l'aspect et mots-clés (séparés par des virgules, dans toutes les langues utiles).</p>
        <div className="space-y-2">{custom.map((c, i) => <div key={i} className="grid gap-2 sm:grid-cols-[1fr_2fr_auto]"><Input placeholder="Ex. Ambiance" value={c.name} onChange={(e) => setCustom(custom.map((x, k) => (k === i ? { ...x, name: e.target.value } : x)))} /><Input placeholder="ambiance, musique, 7ala" value={c.keywords} onChange={(e) => setCustom(custom.map((x, k) => (k === i ? { ...x, keywords: e.target.value } : x)))} /><Button variant="ghost" size="icon" aria-label="Retirer" onClick={() => setCustom(custom.filter((_, k) => k !== i))}><X className="h-4 w-4" /></Button></div>)}</div>
        <Button variant="outline" size="sm" className="mt-2" onClick={() => setCustom([...custom, { name: "", keywords: "" }])}><Plus className="h-4 w-4" />Ajouter un aspect</Button></div>
      <div><p className="mb-2 text-sm font-medium">Langues à analyser</p><div className="flex flex-wrap gap-4">{LANGS.map(([k, l]) => <label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={s.languages.includes(k)} onChange={() => toggleLang(k)} />{l}</label>)}</div></div>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Période d'analyse par défaut (jours)"><Input type="number" min={1} max={3650} value={s.default_period_days} onChange={(e) => onChange({ ...s, default_period_days: Number(e.target.value) })} /></Field>
        <Field label="Sensibilité des alertes (seuil z)" hint="2 = alerte seulement si l'écart est statistiquement significatif"><Input type="number" min={1} max={5} step={0.1} value={s.alert_z} onChange={(e) => onChange({ ...s, alert_z: Number(e.target.value) })} /></Field></div>
    </div>
  );
}

export const settingsPayload = (s: SettingsData, custom: { name: string; keywords: string }[], extra: object = {}) => ({
  aspects: s.aspects.filter((a) => a.is_active).map((a) => a.name).concat(custom.filter((c) => c.name.trim()).map((c) => c.name.trim())),
  custom_aspects: custom.filter((c) => c.name.trim()).map((c) => ({ name: c.name.trim(), keywords: c.keywords.split(",").map((k) => k.trim()).filter(Boolean) })),
  languages: s.languages, default_period_days: s.default_period_days, alert_z: s.alert_z, ...extra,
});
export const saveSettings = (body: object) => put("/companies/settings", body);
export function useCustomInit(s?: SettingsData) {
  const [custom, setCustom] = useState<{ name: string; keywords: string }[]>([]);
  const done = useRef(false);
  useEffect(() => { if (s && !done.current) { done.current = true; setCustom(s.aspects.filter((a) => a.is_custom).map((a) => ({ name: a.name, keywords: (a.keywords || []).join(", ") }))); } }, [s]);
  return [custom, setCustom] as const;
}
