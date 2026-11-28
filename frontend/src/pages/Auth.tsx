import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { Button, ErrorBox, Field, Input, Select } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { post } from "@/services/api";
import { errMsg } from "@/utils/format";

function AuthFrame({ title, sub, children, wide }: { title: string; sub?: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <aside className="relative hidden flex-col justify-between bg-ink p-10 text-white lg:flex">
        <Link to="/"><Logo light /></Link>
        <div className="max-w-md">
          <p className="font-display text-3xl font-semibold leading-tight">Comprendre vos clients, quelle que soit la langue dans laquelle ils vous écrivent.</p>
          <p className="mt-4 text-sm text-indigo-200/80">Darija, Arabizi, arabe, français, anglais : un seul tableau de bord pour les avis de votre entreprise.</p>
        </div>
        <p className="text-xs text-indigo-300/60">© VoC Insight Morocco</p>
      </aside>
      <main className="flex items-center justify-center px-5 py-10">
        <div className={wide ? "w-full max-w-xl" : "w-full max-w-sm"}>
          <Link to="/" className="mb-8 block lg:hidden"><Logo /></Link>
          <h1 className="text-2xl font-semibold">{title}</h1>
          {sub && <p className="mb-6 mt-1 text-sm text-slate-500">{sub}</p>}
          {children}
        </div>
      </main>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const m = useMutation({ mutationFn: () => login(email, password), onSuccess: (u) => nav(u.is_superadmin ? "/admin" : loc.state?.from || "/app", { replace: true }) });
  const submit = (e: FormEvent) => { e.preventDefault(); m.mutate(); };
  return (
    <AuthFrame title="Connexion" sub="Accédez à votre espace VoC Insight Morocco.">
      <form onSubmit={submit} className="space-y-4">
        {m.isError && <ErrorBox message={errMsg(m.error)} />}
        <Field label="E-mail professionnel"><Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Mot de passe"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <div className="text-right text-sm"><Link to="/forgot-password" className="text-brand hover:underline">Mot de passe oublié ?</Link></div>
        <Button type="submit" className="w-full" loading={m.isPending}>Se connecter</Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">Pas encore de compte ? <Link to="/register" className="font-medium text-brand hover:underline">Créer un compte</Link></p>
    </AuthFrame>
  );
}

const SECTORS = ["Commerce / Retail", "E-commerce", "Restauration", "Hôtellerie & Tourisme", "Banque & Assurance", "Télécoms", "Santé", "Éducation", "Transport & Logistique", "Services", "Autre"];

export function Register() {
  const { register } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ company_name: "", full_name: "", email: "", phone: "", password: "", confirm_password: "", sector: SECTORS[0], country: "Maroc", city: "", accept_terms: false });
  const [local, setLocal] = useState<string | null>(null);
  const m = useMutation({ mutationFn: () => register(f), onSuccess: () => nav("/app/onboarding", { replace: true }) });
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setLocal(null);
    if (f.password !== f.confirm_password) return setLocal("Les mots de passe ne correspondent pas");
    if (f.password.length < 8 || !/\d/.test(f.password) || !/[A-Za-z]/.test(f.password)) return setLocal("Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre");
    if (!f.accept_terms) return setLocal("Vous devez accepter les conditions d'utilisation");
    m.mutate();
  };
  return (
    <AuthFrame title="Créer le compte de votre entreprise" sub="Vous serez le propriétaire du compte et pourrez inviter votre équipe ensuite." wide>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        {(local || m.isError) && <div className="sm:col-span-2"><ErrorBox message={local || errMsg(m.error)} /></div>}
        <Field label="Nom de l'entreprise"><Input required value={f.company_name} onChange={set("company_name")} /></Field>
        <Field label="Nom du responsable"><Input required autoComplete="name" value={f.full_name} onChange={set("full_name")} /></Field>
        <Field label="E-mail professionnel"><Input type="email" required autoComplete="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Téléphone"><Input type="tel" autoComplete="tel" value={f.phone} onChange={set("phone")} /></Field>
        <Field label="Secteur d'activité"><Select value={f.sector} onChange={set("sector")}>{SECTORS.map((s) => <option key={s}>{s}</option>)}</Select></Field>
        <Field label="Pays"><Input value={f.country} onChange={set("country")} /></Field>
        <Field label="Ville"><Input value={f.city} onChange={set("city")} /></Field>
        <div />
        <Field label="Mot de passe" hint="8 caractères minimum, avec lettres et chiffres"><Input type="password" required autoComplete="new-password" value={f.password} onChange={set("password")} /></Field>
        <Field label="Confirmer le mot de passe"><Input type="password" required autoComplete="new-password" value={f.confirm_password} onChange={set("confirm_password")} /></Field>
        <label className="flex items-start gap-2 text-sm text-slate-600 sm:col-span-2">
          <input type="checkbox" className="mt-1" checked={f.accept_terms} onChange={(e) => setF({ ...f, accept_terms: e.target.checked })} />
          J'accepte les conditions d'utilisation et la politique de confidentialité.
        </label>
        <Button type="submit" className="sm:col-span-2" loading={m.isPending}>Créer mon compte</Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">Déjà inscrit ? <Link to="/login" className="font-medium text-brand hover:underline">Se connecter</Link></p>
    </AuthFrame>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const m = useMutation({ mutationFn: () => post<{ message: string; dev_reset_token?: string }>("/auth/forgot-password", { email }) });
  return (
    <AuthFrame title="Mot de passe oublié" sub="Nous vous envoyons un lien valable 30 minutes.">
      {m.isSuccess ? (
        <div className="space-y-3">
          <div className="rounded-md bg-pos-soft px-3 py-2 text-sm text-pos">{m.data.message}</div>
          {m.data.dev_reset_token && (
            <div className="rounded-md border border-warn/40 bg-warn-soft px-3 py-2 text-sm text-warn">
              <b>Mode développement</b> (SMTP non configuré) : <Link className="underline" to={`/reset-password?token=${m.data.dev_reset_token}`}>ouvrir le lien de réinitialisation</Link>
            </div>
          )}
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} className="space-y-4">
          {m.isError && <ErrorBox message={errMsg(m.error)} />}
          <Field label="E-mail"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={m.isPending}>Envoyer le lien</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm"><Link to="/login" className="text-brand hover:underline">Retour à la connexion</Link></p>
    </AuthFrame>
  );
}

export function Reset() {
  const [sp] = useSearchParams();
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [local, setLocal] = useState<string | null>(null);
  const m = useMutation({ mutationFn: () => post("/auth/reset-password", { token: sp.get("token") || "", password: pw }) });
  const submit = (e: FormEvent) => { e.preventDefault(); setLocal(pw !== pw2 ? "Les mots de passe ne correspondent pas" : null); if (pw === pw2) m.mutate(); };
  return (
    <AuthFrame title="Nouveau mot de passe">
      {m.isSuccess ? (
        <div className="space-y-4"><div className="rounded-md bg-pos-soft px-3 py-2 text-sm text-pos">Mot de passe mis à jour.</div><Button asChild className="w-full"><Link to="/login">Se connecter</Link></Button></div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {!sp.get("token") && <ErrorBox message="Lien invalide : jeton manquant." />}
          {(local || m.isError) && <ErrorBox message={local || errMsg(m.error)} />}
          <Field label="Nouveau mot de passe" hint="8 caractères minimum, avec lettres et chiffres"><Input type="password" required value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Field label="Confirmer"><Input type="password" required value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={m.isPending} disabled={!sp.get("token")}>Enregistrer</Button>
        </form>
      )}
    </AuthFrame>
  );
}
