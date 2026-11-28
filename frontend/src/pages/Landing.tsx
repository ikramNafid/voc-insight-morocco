import { BarChart3, FileUp, Gauge, Languages, Layers, Lightbulb, LineChart, ShieldCheck, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { Badge, Button } from "@/components/ui";
import { cn } from "@/utils/cn";

const DEMOS = [
  { id: "fr", label: "Français", dir: "ltr", text: "Livraison lente, mais produit de très bonne qualité", aspects: [["Livraison", "negative"], ["Qualité", "positive"]] },
  { id: "darija", label: "Darija", dir: "rtl", text: "التوصيل بطيء ولكن المنتوج زوين", aspects: [["Livraison", "negative"], ["Qualité", "positive"]] },
  { id: "arabizi", label: "Arabizi", dir: "ltr", text: "Ghali bzaf, walakin l'accueil mzyan 3jbni", aspects: [["Prix", "negative"], ["Service client", "positive"]] },
  { id: "en", label: "English", dir: "ltr", text: "Great product but the price is expensive", aspects: [["Qualité", "positive"], ["Prix", "negative"]] },
] as const;

function HeroDemo() {
  const [i, setI] = useState(0);
  const d = DEMOS[i];
  return (
    <div className="card overflow-hidden shadow-[0_20px_50px_-24px_rgba(21,24,58,.35)]">
      <div className="flex gap-1 border-b border-slate-100 bg-slate-50 p-2" role="tablist">
        {DEMOS.map((x, k) => (
          <button key={x.id} role="tab" aria-selected={k === i} onClick={() => setI(k)} className={cn("rounded-md px-3 py-1.5 text-xs font-medium", k === i ? "bg-white text-brand shadow-sm" : "text-slate-500 hover:text-slate-800")}>{x.label}</button>
        ))}
      </div>
      <div className="space-y-5 p-6">
        <p dir={d.dir} className="text-xl leading-snug text-ink">« {d.text} »</p>
        <div className="flex flex-wrap gap-2">
          {d.aspects.map(([a, s]) => (
            <span key={a} className={cn("inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-sm font-medium", s === "positive" ? "border-pos/30 bg-pos-soft text-pos" : "border-neg/30 bg-neg-soft text-neg")}>
              {a}<span className="text-xs font-normal opacity-80">{s === "positive" ? "positif" : "négatif"}</span>
            </span>
          ))}
        </div>
        <p className="text-[11px] text-slate-400">Exemple illustratif du résultat de l'analyse par aspect (ABSA). Une phrase, deux avis distincts.</p>
      </div>
    </div>
  );
}

const FEATURES = [
  { icon: Languages, t: "Analyse multilingue native", d: "Darija, Arabizi (3, 7, 9…), arabe, français et anglais, avec détection de langue et normalisation dédiées." },
  { icon: Layers, t: "Sentiment par aspect", d: "Prix, qualité, livraison, service client… et vos propres aspects. Une phrase mixte donne un avis par aspect." },
  { icon: LineChart, t: "Évolution et alertes", d: "Suivez la satisfaction dans le temps. Les alertes reposent sur un test statistique, pas sur des seuils arbitraires." },
  { icon: Lightbulb, t: "Recommandations justifiées", d: "Chaque action proposée s'appuie sur des chiffres issus de vos propres retours clients." },
  { icon: FileUp, t: "Tous vos formats", d: "Importez CSV, Excel, PDF (OCR possible) et Word. Doublons, dates et valeurs manquantes sont gérés." },
  { icon: ShieldCheck, t: "Données cloisonnées", d: "Chaque entreprise ne voit que ses propres données, vérifié côté serveur à chaque requête." },
];

export default function Landing() {
  return (
    <div className="bg-white">
      <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-white/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
          <Logo />
          <nav className="hidden gap-7 text-sm text-slate-600 md:flex"><a href="#fonctionnalites" className="hover:text-ink">Fonctionnalités</a><a href="#methode" className="hover:text-ink">Méthode</a><a href="#langues" className="hover:text-ink">Langues</a></nav>
          <div className="flex gap-2"><Button variant="ghost" asChild><Link to="/login">Se connecter</Link></Button><Button asChild><Link to="/register">Créer un compte</Link></Button></div>
        </div>
      </header>

      <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 py-16 lg:grid-cols-[1.05fr_1fr] lg:py-24">
        <div>
          <Badge tone="brand" className="mb-5">Voice of Customer pour le marché marocain</Badge>
          <h1 className="text-4xl font-semibold leading-[1.1] sm:text-5xl">Vos clients écrivent en darija, en arabizi, en français. Vous les comprenez tous.</h1>
          <p className="mt-5 max-w-xl text-lg text-slate-600">VoC Insight Morocco analyse automatiquement les avis de vos clients, détecte ce qui les satisfait ou les frustre, aspect par aspect, et vous indique où agir en premier.</p>
          <div className="mt-8 flex flex-wrap gap-3"><Button size="lg" asChild><Link to="/register">Créer un compte</Link></Button><Button size="lg" variant="outline" asChild><Link to="/login">Se connecter</Link></Button></div>
        </div>
        <HeroDemo />
      </section>

      <section className="border-y border-slate-200 bg-surface">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 md:grid-cols-2">
          <div><h2 className="text-3xl font-semibold">Le problème : un avis, plusieurs langues, plusieurs sujets.</h2></div>
          <p className="text-slate-600">Les outils d'analyse de sentiment classiques ignorent la darija et l'arabizi, et résument un commentaire mixte en une seule note. Résultat : un « avis moyen » qui masque le vrai problème, par exemple une livraison qui se dégrade alors que le produit reste apprécié.</p>
        </div>
      </section>

      <section id="fonctionnalites" className="mx-auto max-w-6xl px-5 py-20">
        <h2 className="max-w-2xl text-3xl font-semibold">Ce que vous obtenez</h2>
        <div className="mt-10 grid gap-x-10 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.t} className="flex gap-3.5"><f.icon className="mt-1 h-5 w-5 shrink-0 text-brand" /><div><h3 className="text-[15px] font-semibold">{f.t}</h3><p className="mt-1 text-sm text-slate-600">{f.d}</p></div></div>
          ))}
        </div>
      </section>

      <section id="methode" className="bg-ink py-20 text-white">
        <div className="mx-auto max-w-6xl px-5">
          <h2 className="max-w-2xl text-3xl font-semibold text-white">De l'import au plan d'action</h2>
          <ol className="mt-10 grid gap-4 md:grid-cols-5">
            {["Import CSV, Excel, PDF, Word", "Nettoyage et dédoublonnage", "Détection de langue et normalisation", "Sentiment et aspects", "Tableau de bord et recommandations"].map((s, k) => (
              <li key={s} className="rounded-xl border border-ink-line bg-ink-soft p-4 text-sm"><span className="font-display text-2xl text-indigo-300">{k + 1}</span><p className="mt-2 text-indigo-100">{s}</p></li>
            ))}
          </ol>
        </div>
      </section>

      <section id="langues" className="mx-auto max-w-6xl px-5 py-20">
        <h2 className="text-3xl font-semibold">Cinq façons d'écrire, un seul tableau de bord</h2>
        <div className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[["Darija", "ديال، بزاف، زوين"], ["Arabizi", "mzyan, 3jbni, 9wi"], ["Arabe", "ممتاز، سريع"], ["Français", "très bonne qualité"], ["Anglais", "fast delivery"]].map(([l, e]) => (
            <div key={l} className="card p-4"><p className="font-semibold text-ink">{l}</p><p className="mt-1 text-sm text-slate-500" dir="auto">{e}</p></div>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 pb-20">
        <div className="flex flex-col items-start justify-between gap-6 rounded-xl bg-brand px-8 py-10 text-white md:flex-row md:items-center">
          <div><h2 className="text-2xl font-semibold text-white">Importez votre premier fichier d'avis.</h2><p className="mt-1 text-indigo-100">Votre tableau de bord est prêt en quelques minutes.</p></div>
          <Button size="lg" variant="outline" asChild className="border-white bg-white text-brand hover:bg-indigo-50"><Link to="/register">Créer un compte</Link></Button>
        </div>
      </section>
      <footer className="border-t border-slate-200 py-8 text-center text-sm text-slate-500">© VoC Insight Morocco</footer>
    </div>
  );
}
