import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  ChevronRight,
  FileSpreadsheet,
  Languages,
  Lightbulb,
  MessageSquareText,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Upload,
  Workflow,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { Badge, Button } from "@/components/ui";
import { cn } from "@/utils/cn";

const DEMOS = [
  {
    id: "darija",
    label: "Darija",
    language: "Darija détectée",
    dir: "rtl",
    text: "التوصيل بطيء ولكن المنتوج زوين",
    aspects: [
      { name: "التوصيل · Livraison", sentiment: "negative" },
      { name: "المنتوج · Produit", sentiment: "positive" },
    ],
    summary:
      "Le commentaire exprime deux opinions différentes : une insatisfaction concernant la livraison et une satisfaction concernant le produit.",
  },
  {
    id: "arabizi",
    label: "Arabizi",
    language: "Arabizi détecté",
    dir: "ltr",
    text: "Ghali bzaf, walakin l'accueil mzyan 3jbni",
    aspects: [
      { name: "Prix", sentiment: "negative" },
      { name: "Service client", sentiment: "positive" },
    ],
    summary:
      "Le prix est perçu négativement, tandis que l'accueil reçoit une appréciation positive.",
  },
  {
    id: "fr",
    label: "Français",
    language: "Français détecté",
    dir: "ltr",
    text: "Livraison lente, mais produit de très bonne qualité",
    aspects: [
      { name: "Livraison", sentiment: "negative" },
      { name: "Qualité", sentiment: "positive" },
    ],
    summary:
      "Le client distingue clairement son expérience de livraison de son appréciation du produit.",
  },
  {
    id: "en",
    label: "English",
    language: "English detected",
    dir: "ltr",
    text: "Great product but the price is expensive",
    aspects: [
      { name: "Product quality", sentiment: "positive" },
      { name: "Price", sentiment: "negative" },
    ],
    summary:
      "The product is appreciated, while its price is considered too high.",
  },
] as const;

const CAPABILITIES = [
  {
    icon: Languages,
    number: "01",
    title: "Compréhension multilingue",
    description:
      "Analysez des retours rédigés en Darija, Arabizi, arabe, français et anglais, dans les langues utilisées par vos clients.",
  },
  {
    icon: ScanSearch,
    number: "02",
    title: "Sentiment par aspect",
    description:
      "Distinguez les opinions sur le prix, la qualité, la livraison ou le service client, même lorsqu'un avis mélange le positif et le négatif.",
  },
  {
    icon: TrendingUp,
    number: "03",
    title: "Suivi de la satisfaction",
    description:
      "Explorez les tendances, comparez les retours et repérez les sujets qui méritent une attention particulière.",
  },
  {
    icon: Lightbulb,
    number: "04",
    title: "Recommandations exploitables",
    description:
      "Appuyez vos pistes d'amélioration sur les données et les opinions exprimées dans vos propres retours clients.",
  },
];

const STEPS = [
  {
    icon: Upload,
    title: "Importez vos données",
    description:
      "Ajoutez vos fichiers d'avis clients pour commencer l'analyse.",
    detail: "CSV · Excel · PDF · Word",
  },
  {
    icon: Workflow,
    title: "Préparez les retours",
    description:
      "Les données sont préparées : nettoyage, dédoublonnage et traitement du texte.",
    detail: "Préparation des données",
  },
  {
    icon: MessageSquareText,
    title: "Analysez les opinions",
    description:
      "La langue, le sentiment et les aspects évoqués dans les commentaires sont étudiés.",
    detail: "Langue · Sentiment · Aspects",
  },
  {
    icon: BarChart3,
    title: "Explorez les résultats",
    description:
      "Consultez vos indicateurs et identifiez les sujets sur lesquels agir.",
    detail: "Tableau de bord · Recommandations",
  },
];

const USE_CASES = [
  {
    title: "E-commerce & retail",
    description:
      "Comprendre les retours sur les produits, les prix, la livraison et l'expérience d'achat.",
    icon: FileSpreadsheet,
  },
  {
    title: "Hôtellerie & restauration",
    description:
      "Explorer les avis sur l'accueil, la qualité du service et l'expérience globale.",
    icon: MessageSquareText,
  },
  {
    title: "Services & livraison",
    description:
      "Repérer les irritants récurrents dans les retours liés au parcours client.",
    icon: ScanSearch,
  },
];

function SectionHeading({
  eyebrow,
  title,
  description,
  centered = false,
}: {
  eyebrow: string;
  title: string;
  description?: string;
  centered?: boolean;
}) {
  return (
    <div className={cn("max-w-2xl", centered && "mx-auto text-center")}>
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-brand">
        {eyebrow}
      </p>
      <h2 className="mt-3 text-3xl font-semibold leading-tight sm:text-4xl">
        {title}
      </h2>
      {description && (
        <p className="mt-4 text-base leading-7 text-slate-600">{description}</p>
      )}
    </div>
  );
}

function AnalysisPreview() {
  const [activeDemo, setActiveDemo] = useState(0);
  const demo = DEMOS[activeDemo];

  return (
    <div className="relative mx-auto w-full max-w-xl">
      <div className="absolute -inset-4 rounded-[2rem] bg-indigo-100/70 blur-2xl" />
      <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_28px_80px_-36px_rgba(30,41,90,.38)]">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div>
            <p className="text-sm font-semibold text-ink">Aperçu d'analyse</p>
            <p className="mt-0.5 text-xs text-slate-500">
              Exemple illustratif · Analyse par aspect
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            Démonstration
          </span>
        </div>

        <div className="flex gap-1 overflow-x-auto border-b border-slate-100 bg-slate-50/80 px-4 py-2">
          {DEMOS.map((item, index) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={activeDemo === index}
              onClick={() => setActiveDemo(index)}
              className={cn(
                "shrink-0 rounded-lg px-3 py-2 text-xs font-medium transition",
                activeDemo === index
                  ? "bg-white text-brand shadow-sm ring-1 ring-slate-200"
                  : "text-slate-500 hover:bg-white hover:text-slate-800",
              )}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="space-y-5 p-5 sm:p-6">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">
                Commentaire client
              </span>
              <span className="text-xs text-slate-400">{demo.language}</span>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <p
                dir={demo.dir}
                className="text-lg leading-relaxed text-ink sm:text-xl"
              >
                « {demo.text} »
              </p>
            </div>
          </div>

          <div>
            <div className="mb-3 flex items-center justify-between">
              <p className="text-sm font-semibold text-ink">
                Opinions identifiées
              </p>
              <span className="text-xs text-slate-400">Par aspect</span>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {demo.aspects.map((aspect) => (
                <div
                  key={aspect.name}
                  className={cn(
                    "flex items-center justify-between gap-2 rounded-xl border px-3 py-3",
                    aspect.sentiment === "positive"
                      ? "border-emerald-100 bg-emerald-50/70"
                      : "border-rose-100 bg-rose-50/70",
                  )}
                >
                  <span className="text-sm font-medium text-slate-700">
                    {aspect.name}
                  </span>
                  <span
                    className={cn(
                      "shrink-0 rounded-full px-2 py-1 text-[11px] font-semibold",
                      aspect.sentiment === "positive"
                        ? "bg-emerald-100 text-emerald-700"
                        : "bg-rose-100 text-rose-700",
                    )}
                  >
                    {aspect.sentiment === "positive" ? "Positif" : "Négatif"}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-indigo-50/80 p-4">
            <div className="mb-1 flex items-center gap-2 text-xs font-semibold text-indigo-800">
              <Sparkles className="h-3.5 w-3.5" />
              Lecture de l'analyse
            </div>
            <p className="text-sm leading-6 text-indigo-950/80">
              {demo.summary}
            </p>
          </div>
          <p className="text-[11px] leading-5 text-slate-400">
            Les résultats affichés sont des exemples de démonstration et ne
            proviennent pas d'une analyse en direct.
          </p>
        </div>
      </div>
    </div>
  );
}

export default function Landing() {
  return (
    <div className="overflow-hidden bg-white text-slate-800">
      <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 py-3 sm:px-8">
          <Logo />
          <nav className="hidden items-center gap-8 text-sm font-medium text-slate-600 lg:flex">
            <a href="#solution" className="transition hover:text-brand">
              La solution
            </a>
            <a href="#fonctionnement" className="transition hover:text-brand">
              Fonctionnement
            </a>
            <a href="#capacites" className="transition hover:text-brand">
              Capacités
            </a>
            <a href="#cas-usage" className="transition hover:text-brand">
              Cas d'usage
            </a>
          </nav>
          <div className="flex items-center gap-2">
            <Button variant="ghost" asChild>
              <Link to="/login">Se connecter</Link>
            </Button>
            <Button asChild>
              <Link to="/register" className="inline-flex items-center gap-2">
                Créer un compte <ArrowRight className="h-4 w-4" />
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <main>
        <section className="relative isolate">
          <div className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_top_right,_rgba(99,102,241,.11),_transparent_48%),linear-gradient(to_bottom,_#fff,_#fbfcff)]" />
          <div className="mx-auto grid max-w-7xl items-center gap-14 px-5 py-16 sm:px-8 sm:py-20 lg:grid-cols-[1.02fr_.98fr] lg:gap-10 lg:py-28">
            <div className="max-w-2xl">
              <Badge tone="brand" className="mb-6">
                Customer intelligence · Morocco
              </Badge>
              <h1 className="text-4xl font-semibold leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-[3.65rem]">
                Comprenez vos clients.
                <span className="mt-2 block text-brand">
                  Dans toutes les langues qu'ils parlent.
                </span>
              </h1>
              <p className="mt-6 max-w-xl text-lg leading-8 text-slate-600">
                Transformez les avis clients en informations utiles. Analysez
                les sentiments et les opinions par aspect, même lorsque vos
                clients s'expriment en Darija, en Arabizi, en arabe, en français
                ou en anglais.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <Button size="lg" asChild>
                  <Link
                    to="/register"
                    className="inline-flex items-center gap-2"
                  >
                    Créer mon espace <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button size="lg" variant="outline" asChild>
                  <a href="#fonctionnement">Découvrir la solution</a>
                </Button>
              </div>
              <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs font-medium text-slate-500">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  Plusieurs langues
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  Analyse par aspect
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  Données cloisonnées
                </span>
              </div>
            </div>
            <AnalysisPreview />
          </div>
        </section>

        <section
          id="solution"
          className="border-y border-slate-200 bg-slate-50/80"
        >
          <div className="mx-auto grid max-w-7xl gap-8 px-5 py-16 sm:px-8 lg:grid-cols-[.85fr_1.15fr] lg:items-center lg:py-20">
            <SectionHeading
              eyebrow="Le défi"
              title="Un avis client ne se résume pas à une seule note."
              description="Un commentaire peut exprimer plusieurs opinions à la fois. Une bonne expérience produit peut coexister avec une livraison décevante ou un prix jugé trop élevé."
            />
            <div className="grid gap-3 sm:grid-cols-3">
              {[
                {
                  icon: Languages,
                  title: "Plusieurs langues",
                  text: "Les clients écrivent comme ils parlent, parfois en mélangeant les langues.",
                },
                {
                  icon: MessageSquareText,
                  title: "Avis nuancés",
                  text: "Un même commentaire peut contenir des opinions positives et négatives.",
                },
                {
                  icon: BarChart3,
                  title: "Beaucoup de retours",
                  text: "Les volumes de commentaires rendent l'analyse manuelle difficile.",
                },
              ].map((item) => (
                <div
                  key={item.title}
                  className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                >
                  <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-brand">
                    <item.icon className="h-5 w-5" />
                  </div>
                  <h3 className="text-sm font-semibold text-ink">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {item.text}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section
          id="fonctionnement"
          className="mx-auto max-w-7xl px-5 py-20 sm:px-8 lg:py-24"
        >
          <SectionHeading
            eyebrow="Le parcours"
            title="De vos données à une meilleure compréhension client."
            description="Un parcours structuré pour passer de fichiers de retours clients à une lecture plus claire des attentes et des irritants."
            centered
          />
          <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((step, index) => (
              <div
                key={step.title}
                className="relative rounded-2xl border border-slate-200 bg-white p-6 shadow-[0_4px_20px_-16px_rgba(15,23,42,.3)]"
              >
                <div className="mb-5 flex items-center justify-between">
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-brand">
                    <step.icon className="h-5 w-5" />
                  </div>
                  <span className="font-display text-sm font-semibold text-indigo-300">
                    0{index + 1}
                  </span>
                </div>
                <h3 className="text-base font-semibold text-ink">
                  {step.title}
                </h3>
                <p className="mt-2 min-h-[72px] text-sm leading-6 text-slate-600">
                  {step.description}
                </p>
                <p className="mt-4 border-t border-slate-100 pt-4 text-xs font-semibold text-brand">
                  {step.detail}
                </p>
              </div>
            ))}
          </div>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-2 text-xs text-slate-500">
            <FileSpreadsheet className="h-4 w-4" />
            Formats pris en charge selon le parcours d'import : CSV, Excel, PDF
            et Word.
          </div>
        </section>

        <section id="capacites" className="bg-ink py-20 text-white lg:py-24">
          <div className="mx-auto max-w-7xl px-5 sm:px-8">
            <div className="grid gap-10 lg:grid-cols-[.8fr_1.2fr] lg:items-end">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-300">
                  La plateforme
                </p>
                <h2 className="mt-3 text-3xl font-semibold leading-tight text-white sm:text-4xl">
                  Les bonnes informations pour comprendre l'expérience client.
                </h2>
              </div>
              <p className="max-w-xl text-base leading-7 text-indigo-100/75">
                Au-delà d'un sentiment global, explorez les sujets précis qui
                influencent la perception de vos clients et suivez leur
                évolution.
              </p>
            </div>
            <div className="mt-12 grid gap-4 sm:grid-cols-2">
              {CAPABILITIES.map((capability) => (
                <div
                  key={capability.number}
                  className="rounded-2xl border border-white/10 bg-white/[0.06] p-6 transition hover:border-indigo-300/40 hover:bg-white/[0.09]"
                >
                  <div className="flex items-start justify-between">
                    <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-400/15 text-indigo-200">
                      <capability.icon className="h-5 w-5" />
                    </div>
                    <span className="font-display text-sm text-indigo-300/70">
                      {capability.number}
                    </span>
                  </div>
                  <h3 className="mt-5 text-lg font-semibold text-white">
                    {capability.title}
                  </h3>
                  <p className="mt-2 text-sm leading-6 text-indigo-100/70">
                    {capability.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="mx-auto grid max-w-7xl items-center gap-12 px-5 py-20 sm:px-8 lg:grid-cols-2 lg:py-24">
          <div>
            <SectionHeading
              eyebrow="Une approche adaptée au Maroc"
              title="La diversité linguistique devient une source d'information."
              description="Les retours clients ne sont pas toujours rédigés dans une seule langue. VoC Insight Morocco met l'accent sur les formes d'expression rencontrées dans le contexte marocain, sans oublier les commentaires en français et en anglais."
            />
            <div className="mt-7 flex flex-wrap gap-2">
              {[
                ["Darija", "العربية المغربية"],
                ["Arabizi", "mzyan · 3jbni · 9wi"],
                ["Arabe", "العربية"],
                ["Français", "Très bonne qualité"],
                ["English", "Great experience"],
              ].map(([language, example]) => (
                <div
                  key={language}
                  className="rounded-xl border border-slate-200 bg-white px-4 py-3"
                >
                  <p className="text-sm font-semibold text-ink">{language}</p>
                  <p className="mt-1 text-xs text-slate-500" dir="auto">
                    {example}
                  </p>
                </div>
              ))}
            </div>
          </div>
          <div className="rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-sky-50 p-7 sm:p-9">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-brand shadow-sm">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <h3 className="mt-6 text-2xl font-semibold text-ink">
              Vos données restent séparées.
            </h3>
            <p className="mt-3 text-sm leading-7 text-slate-600">
              La plateforme applique une séparation des données par entreprise :
              chaque organisation accède à son propre espace et à ses propres
              retours clients.
            </p>
            <div className="mt-6 flex items-start gap-3 rounded-xl border border-indigo-100 bg-white/80 p-4">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
              <p className="text-sm leading-6 text-slate-600">
                Les contrôles d'accès sont également appliqués côté serveur.
              </p>
            </div>
          </div>
        </section>

        <section
          id="cas-usage"
          className="border-y border-slate-200 bg-slate-50/80 py-20"
        >
          <div className="mx-auto max-w-7xl px-5 sm:px-8">
            <SectionHeading
              eyebrow="Cas d'usage"
              title="Comprendre les retours, quel que soit votre secteur."
              description="Quelques exemples de contextes dans lesquels l'analyse des avis peut aider les équipes à mieux comprendre l'expérience de leurs clients."
              centered
            />
            <div className="mt-10 grid gap-4 md:grid-cols-3">
              {USE_CASES.map((useCase) => (
                <div
                  key={useCase.title}
                  className="rounded-2xl border border-slate-200 bg-white p-6"
                >
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-brand">
                    <useCase.icon className="h-5 w-5" />
                  </div>
                  <h3 className="mt-5 text-base font-semibold text-ink">
                    {useCase.title}
                  </h3>
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {useCase.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-7xl px-5 py-20 sm:px-8 lg:py-24">
          <div className="relative overflow-hidden rounded-3xl bg-brand px-7 py-12 text-white sm:px-12 sm:py-14">
            <div className="absolute -right-20 -top-28 h-80 w-80 rounded-full border-[50px] border-white/5" />
            <div className="absolute -bottom-36 right-40 h-72 w-72 rounded-full bg-indigo-400/20 blur-3xl" />
            <div className="relative flex flex-col items-start justify-between gap-8 md:flex-row md:items-center">
              <div className="max-w-2xl">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-200">
                  Passez à l'action
                </p>
                <h2 className="mt-3 text-3xl font-semibold leading-tight text-white sm:text-4xl">
                  Faites parler vos retours clients.
                </h2>
                <p className="mt-4 max-w-xl text-base leading-7 text-indigo-100">
                  Centralisez vos avis, comprenez les opinions exprimées et
                  identifiez les sujets qui méritent votre attention.
                </p>
              </div>
              <Button
                size="lg"
                variant="outline"
                asChild
                className="shrink-0 border-white bg-white text-brand hover:bg-indigo-50"
              >
                <Link to="/register" className="inline-flex items-center gap-2">
                  Créer mon espace <ChevronRight className="h-4 w-4" />
                </Link>
              </Button>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-col gap-5 px-5 py-8 sm:px-8 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-3">
            <Logo />
            <span className="hidden text-xs text-slate-400 sm:inline">
              Comprendre les voix de vos clients.
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-5 text-sm text-slate-500">
            <a href="#solution" className="hover:text-brand">
              La solution
            </a>
            <a href="#fonctionnement" className="hover:text-brand">
              Fonctionnement
            </a>
            <Link to="/login" className="hover:text-brand">
              Connexion
            </Link>
            <Link to="/register" className="hover:text-brand">
              Inscription
            </Link>
          </div>
          <p className="text-xs text-slate-400">
            © {new Date().getFullYear()} VoC Insight Morocco
          </p>
        </div>
      </footer>
    </div>
  );
}
