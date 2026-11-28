import { useMutation } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { Button, Card, ErrorBox, Spinner } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { put } from "@/services/api";
import { errMsg } from "@/utils/format";
import { AnalysisForm, BrandForm, GeneralForm, saveSettings, settingsPayload, useCustomInit, useProfile, useSettings, type Profile, type SettingsData } from "./Forms";

const STEPS = ["Informations générales", "Identité de marque", "Configuration des analyses"];

export default function Onboarding() {
  const nav = useNavigate();
  const { refresh } = useAuth();
  const prof = useProfile();
  const sets = useSettings();
  const [p, setP] = useState<Profile | null>(null);
  const [s, setS] = useState<SettingsData | null>(null);
  const [custom, setCustom] = useCustomInit(sets.data);
  const [step, setStep] = useState(0);
  useEffect(() => { if (prof.data && !p) setP(prof.data); }, [prof.data, p]);
  useEffect(() => { if (sets.data && !s) setS(sets.data); }, [sets.data, s]);
  const finish = useMutation({
    mutationFn: async () => { await put("/companies/profile", { ...p, has_logo: undefined }); await saveSettings(settingsPayload(s!, custom, { complete_onboarding: true })); },
    onSuccess: async () => { await refresh(); nav("/app", { replace: true }); },
  });
  if (!p || !s) return <Spinner />;
  return (
    <div className="min-h-screen bg-surface">
      <div className="mx-auto max-w-3xl px-5 py-10">
        <Logo className="mb-8" />
        <h1 className="text-2xl font-semibold">Configurons votre espace</h1>
        <p className="mb-6 mt-1 text-sm text-slate-500">Trois étapes rapides. Tout reste modifiable plus tard dans les paramètres.</p>
        <ol className="mb-6 flex gap-2">{STEPS.map((t, i) => (
          <li key={t} className={`flex flex-1 items-center gap-2 rounded-lg border px-3 py-2 text-sm ${i === step ? "border-brand bg-white font-medium text-brand" : i < step ? "border-pos/40 bg-pos-soft text-pos" : "border-slate-200 bg-white text-slate-400"}`}>
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-xs">{i < step ? <Check className="h-3 w-3" /> : i + 1}</span><span className="hidden sm:inline">{t}</span></li>))}</ol>
        <Card className="p-6">
          <h2 className="mb-4 text-lg font-semibold">{STEPS[step]}</h2>
          {step === 0 && <GeneralForm p={p} onChange={setP} />}
          {step === 1 && <BrandForm p={p} onChange={setP} />}
          {step === 2 && <AnalysisForm s={s} onChange={setS} custom={custom} setCustom={setCustom} />}
          {finish.isError && <div className="mt-4"><ErrorBox message={errMsg(finish.error)} /></div>}
          <div className="mt-6 flex justify-between">
            <Button variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>Retour</Button>
            {step < 2 ? <Button onClick={() => setStep(step + 1)} disabled={step === 0 && !p.name?.trim()}>Continuer</Button> : <Button onClick={() => finish.mutate()} loading={finish.isPending}>Terminer la configuration</Button>}
          </div>
        </Card>
      </div>
    </div>
  );
}
