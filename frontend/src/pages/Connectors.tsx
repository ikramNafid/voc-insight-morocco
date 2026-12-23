import { useMutation, useQuery } from "@tanstack/react-query";
import { Facebook, Instagram, MapPin, Music2, Plug } from "lucide-react";
import { Badge, Button, Card, ErrorBox, PageHeader, Spinner, statusTone } from "@/components/ui";
import { get, post } from "@/services/api";
import { errMsg, fmtDateTime } from "@/utils/format";

interface Conn { kind: string; label: string; status: string; scopes: string[]; required_env: string[]; docs: string; credentials_configured: boolean; last_sync_at: string | null; note: string }
const ICON: Record<string, typeof Plug> = { google_maps: MapPin, facebook: Facebook, instagram: Instagram, tiktok: Music2 };
const STATUS_FR: Record<string, string> = { not_configured: "Non configuré", not_connected: "Non connecté", connected: "Connecté" };

export default function Connectors() {
  const { data, isLoading } = useQuery({ queryKey: ["connectors"], queryFn: () => get<Conn[]>("/connectors") });
  const sync = useMutation({ mutationFn: (k: string) => post(`/connectors/${k}/sync`) });
  if (isLoading) return <Spinner />;
  return (
    <>
      <PageHeader title="Connecteurs" desc="Ces intégrations utilisent les API officielles. Aucune connexion n'est simulée : elles restent inactives tant que les identifiants de l'application ne sont pas configurés sur le serveur." />
      {sync.isError && <div className="mb-4"><ErrorBox message={errMsg(sync.error)} /></div>}
      <div className="grid gap-4 md:grid-cols-2">
        {data?.map((c) => {
          const I = ICON[c.kind] || Plug;
          return (
            <Card key={c.kind} className="p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3"><div className="rounded-lg bg-slate-100 p-2.5"><I className="h-5 w-5 text-ink" /></div><div><h3 className="font-semibold">{c.label}</h3><p className="text-xs text-slate-500">Dernière synchronisation : {fmtDateTime(c.last_sync_at)}</p></div></div>
                <Badge tone={statusTone(c.status)}>{STATUS_FR[c.status] || c.status}</Badge>
              </div>
              <p className="mt-4 text-sm text-slate-600">{c.note}</p>
              <details className="mt-3 text-sm"><summary className="cursor-pointer text-brand">Autorisations et configuration</summary>
                <p className="mt-2 text-xs text-slate-500">{c.docs}</p>
                <p className="mt-2 text-xs"><b>Autorisations demandées :</b> {c.scopes.join(", ")}</p>
                <p className="mt-1 text-xs"><b>Variables serveur :</b> <code>{c.required_env.join(", ")}</code></p></details>
              <div className="mt-4 flex gap-2"><Button size="sm" variant="outline" disabled>Connecter</Button><Button size="sm" variant="ghost" onClick={() => sync.mutate(c.kind)} loading={sync.isPending && sync.variables === c.kind}>Synchroniser</Button></div>
            </Card>
          );
        })}
      </div>
    </>
  );
}
