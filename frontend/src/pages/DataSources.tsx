import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileUp, Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Field, Modal, PageHeader, Select, Spinner, statusTone, Table, Td, Th } from "@/components/ui";
import { api, get, post } from "@/services/api";
import type { ImportJob } from "@/types";
import { errMsg, fmtDateTime, SOURCE_LABEL } from "@/utils/format";

interface UploadRes { job: ImportJob; columns: string[]; detected_mapping: Record<string, string | null>; preview: Record<string, string>[]; info: { warning?: string; ocr_pages?: number } }
const FIELDS: { k: string; l: string; req?: boolean }[] = [
  { k: "text", l: "Texte du feedback", req: true },
  { k: "date", l: "Date" },
  { k: "source", l: "Source" },
  { k: "rating", l: "Note" },
  { k: "author", l: "Auteur" },
  { k: "external_id", l: "ID externe (déduplication)" },
  { k: "business_name", l: "Établissement" },
  { k: "language", l: "Langue (information)" },
];
const STATUS_FR: Record<string, string> = { pending: "En attente", processing: "En cours", completed: "Terminé", failed: "Échec" };

function JobDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { data } = useQuery({ queryKey: ["job", id], queryFn: () => get<ImportJob>(`/import/${id}`) });
  const st = data?.report?.stats;
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Rapport d'importation" wide>
      {!data ? <Spinner /> : (
        <div className="space-y-4 text-sm">
          <p className="font-medium">{data.filename} <Badge tone={statusTone(data.status)}>{STATUS_FR[data.status]}</Badge></p>
          {data.report?.error && <ErrorBox message={data.report.error} />}
          {st && <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{[["Lignes lues", st.total], ["Importés", data.imported], ["Doublons", data.duplicates], ["Rejetés", data.rejected], ["Doublons dans le fichier", st.duplicates_in_file], ["Doublons déjà en base", st.duplicates_in_db], ["Sans date", st.missing_dates]].map(([l, v]) => <div key={l as string} className="rounded-md bg-slate-50 p-3"><p className="text-xs text-slate-500">{l}</p><p className="text-lg font-semibold tabular-nums">{v as number}</p></div>)}</div>}
          {data.report?.extraction?.warning && <ErrorBox message={data.report.extraction.warning} />}
          {!!data.report?.rejected_rows?.length && (
            <div><p className="mb-1 font-medium">Lignes rejetées{data.report.rejected_truncated && " (200 premières)"}</p>
              <div className="max-h-48 overflow-auto rounded-md border"><Table><thead><tr><Th>Ligne</Th><Th>Motif</Th></tr></thead><tbody>{data.report.rejected_rows.map((r: { row: number; reason: string }) => <tr key={r.row}><Td>{r.row}</Td><Td>{r.reason}</Td></tr>)}</tbody></Table></div></div>
          )}
        </div>
      )}
    </Modal>
  );
}

export default function DataSources() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [up, setUp] = useState<UploadRes | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [source, setSource] = useState("manual");
  const [runAnalysis, setRunAnalysis] = useState(true);
  const [jobId, setJobId] = useState<number | null>(null);
  const [detail, setDetail] = useState<number | null>(null);

  const upload = useMutation({
    mutationFn: async (file: File) => { const fd = new FormData(); fd.append("file", file); return (await api.post<UploadRes>("/import/upload", fd)).data; },
    onSuccess: (d) => { setUp(d); setMapping(d.detected_mapping); setJobId(null); },
  });
  const confirm = useMutation({
    mutationFn: () => post<ImportJob>(`/import/${up!.job.id}/confirm`, { mapping: Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), default_source: source, run_analysis: runAnalysis }),
    onSuccess: (j) => setJobId(j.id),
  });
  const hist = useQuery({ queryKey: ["imports"], queryFn: () => get<ImportJob[]>("/import/history"), refetchInterval: (q) => (q.state.data?.some((j) => j.status === "processing" || j.status === "pending") && jobId ? 2000 : false) });
  const live = useQuery({ queryKey: ["job-live", jobId], enabled: !!jobId, queryFn: () => get<ImportJob>(`/import/${jobId}`), refetchInterval: (q) => (q.state.data && ["completed", "failed"].includes(q.state.data.status) ? false : 1500) });
  const done = live.data && ["completed", "failed"].includes(live.data.status);
  const reset = () => { setUp(null); setJobId(null); upload.reset(); confirm.reset(); qc.invalidateQueries(); if (fileRef.current) fileRef.current.value = ""; };

  return (
    <>
      <PageHeader title="Data Sources" desc="Importez vos feedbacks : CSV, Excel, PDF ou Word. Rien n'est enregistré avant votre validation." />
      {!up && (
        <Card className="mb-6">
          <div className="p-6">
            <label onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f) upload.mutate(f); }}
              className="flex cursor-pointer flex-col items-center gap-3 rounded-xl border-2 border-dashed border-slate-300 px-6 py-12 text-center hover:border-brand hover:bg-brand-soft/40">
              {upload.isPending ? <Loader2 className="h-7 w-7 animate-spin text-brand" /> : <FileUp className="h-7 w-7 text-brand" />}
              <span className="font-medium text-ink">{upload.isPending ? "Lecture du fichier…" : "Déposez un fichier ou cliquez pour parcourir"}</span>
              <span className="text-sm text-slate-500">CSV · XLSX · PDF (texte ou scanné) · DOCX — 20 Mo maximum</span>
              <input ref={fileRef} type="file" className="sr-only" accept=".csv,.xlsx,.pdf,.docx" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
            </label>
            {upload.isError && <div className="mt-4"><ErrorBox message={errMsg(upload.error)} /></div>}
          </div>
        </Card>
      )}

      {up && !jobId && (
        <Card className="mb-6">
          <CardHeader title={`Validation de « ${up.job.filename} »`} desc={`${up.job.total_rows} lignes détectées · type ${up.job.type.toUpperCase()}`} />
          <div className="space-y-5 p-5">
            {up.info.warning && <ErrorBox message={up.info.warning} />}
            {!!up.info.ocr_pages && <p className="rounded-md bg-brand-soft px-3 py-2 text-sm text-brand-dark">OCR appliqué sur {up.info.ocr_pages} page(s) scannée(s).</p>}
            <div>
              <p className="mb-2 text-sm font-medium">Correspondance des colonnes</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {FIELDS.map((f) => (
                  <Field key={f.k} label={f.l + (f.req ? " *" : "")}>
                    <Select value={mapping[f.k] || ""} onChange={(e) => setMapping({ ...mapping, [f.k]: e.target.value || null })}>
                      <option value="">{f.req ? "— Choisir —" : "— Non utilisée —"}</option>{up.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                    </Select>
                  </Field>
                ))}
                <Field label="Source par défaut" hint="Utilisée si la colonne source est absente ou inconnue">
                  <Select value={source} onChange={(e) => setSource(e.target.value)}>{Object.entries(SOURCE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                </Field>
              </div>
            </div>
            <div>
              <p className="mb-2 text-sm font-medium">Aperçu (10 premières lignes)</p>
              <div className="rounded-md border"><Table>
                <thead><tr>{up.columns.map((c) => <Th key={c} className={mapping.text === c ? "text-brand" : ""}>{c}{mapping.text === c && " · texte"}</Th>)}</tr></thead>
                <tbody>{up.preview.map((r, i) => <tr key={i}>{up.columns.map((c) => <Td key={c} className="max-w-[320px] truncate" dir="auto" title={String(r[c] ?? "")}>{String(r[c] ?? "")}</Td>)}</tr>)}</tbody>
              </Table></div>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={runAnalysis} onChange={(e) => setRunAnalysis(e.target.checked)} />Lancer l'analyse NLP juste après l'import</label>
            {confirm.isError && <ErrorBox message={errMsg(confirm.error)} />}
            <div className="flex gap-2"><Button onClick={() => confirm.mutate()} loading={confirm.isPending} disabled={!mapping.text}>Valider et importer</Button><Button variant="outline" onClick={reset}>Annuler</Button></div>
          </div>
        </Card>
      )}

      {jobId && (
        <Card className="mb-6 p-6">
          {!done ? <div className="flex items-center gap-3 text-sm"><Loader2 className="h-5 w-5 animate-spin text-brand" />Import et analyse en cours… cette page se met à jour automatiquement.</div> : live.data!.status === "failed" ? (
            <div className="space-y-3"><ErrorBox message={live.data!.report?.error || "L'import a échoué."} /><Button variant="outline" onClick={reset}>Nouvel import</Button></div>
          ) : (
            <div className="space-y-3">
              <p className="flex items-center gap-2 font-medium text-pos"><CheckCircle2 className="h-5 w-5" />Import terminé</p>
              <p className="text-sm text-slate-600">{live.data!.imported} feedbacks importés · {live.data!.duplicates} doublons ignorés · {live.data!.rejected} lignes rejetées.</p>
              <div className="flex gap-2"><Button asChild><Link to="/app">Voir le tableau de bord</Link></Button><Button variant="outline" onClick={() => setDetail(jobId)}>Rapport détaillé</Button><Button variant="ghost" onClick={reset}>Nouvel import</Button></div>
            </div>
          )}
        </Card>
      )}

      <Card>
        <CardHeader title="Historique des importations" />
        {hist.isLoading ? <Spinner /> : !hist.data?.length ? <EmptyState title="Aucun import" desc="Vos fichiers importés apparaîtront ici avec leur rapport." /> : (
          <Table>
            <thead><tr><Th>Fichier</Th><Th>Type</Th><Th>Date</Th><Th>Lignes</Th><Th>Importés</Th><Th>Doublons</Th><Th>Rejetées</Th><Th>Statut</Th><Th /></tr></thead>
            <tbody>{hist.data.map((j) => (
              <tr key={j.id}><Td className="max-w-[240px] truncate font-medium">{j.filename}</Td><Td>{j.type.toUpperCase()}</Td><Td>{fmtDateTime(j.created_at)}</Td><Td className="tabular-nums">{j.total_rows}</Td><Td className="tabular-nums">{j.imported}</Td><Td className="tabular-nums">{j.duplicates}</Td><Td className="tabular-nums">{j.rejected}</Td>
                <Td><Badge tone={statusTone(j.status)}>{STATUS_FR[j.status] || j.status}</Badge></Td><Td><Button size="sm" variant="ghost" onClick={() => setDetail(j.id)}>Rapport</Button></Td></tr>
            ))}</tbody>
          </Table>
        )}
      </Card>
      {detail && <JobDetail id={detail} onClose={() => setDetail(null)} />}
    </>
  );
}
