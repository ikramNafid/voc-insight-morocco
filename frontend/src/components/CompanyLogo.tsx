import { useQuery } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { api, get } from "@/services/api";
import { cn } from "@/utils/cn";

/** Logo de l'entreprise. L'endpoint est protégé par JWT : on le récupère en blob (une balise <img> ne peut pas envoyer l'en-tête Authorization). */
export function CompanyLogo({ className, fallback = true }: { className?: string; fallback?: boolean }) {
  const profile = useQuery({ queryKey: ["profile"], queryFn: () => get<{ has_logo: boolean; name: string }>("/companies/profile") });
  const has = !!profile.data?.has_logo;
  const logo = useQuery({
    queryKey: ["logo"],
    enabled: has,
    staleTime: Infinity,
    queryFn: async () => URL.createObjectURL((await api.get("/companies/logo", { responseType: "blob" })).data as Blob),
  });
  if (has && logo.data) return <img src={logo.data} alt={`Logo ${profile.data?.name || ""}`} className={cn("h-8 w-8 rounded-md bg-white object-contain", className)} />;
  if (!fallback) return null;
  return <span className={cn("flex h-8 w-8 items-center justify-center rounded-md bg-slate-100 text-slate-400", className)} aria-hidden><Building2 className="h-4 w-4" /></span>;
}
