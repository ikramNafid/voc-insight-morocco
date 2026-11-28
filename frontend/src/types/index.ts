export interface UserInfo {
  id: number; email: string; full_name: string; is_superadmin: boolean; role: string | null;
  company: { id: number; name: string; onboarding_done: boolean; brand_colors?: { primary?: string } | null; logo: boolean } | null;
}
export interface Kpis { total: number; analyzed: number; positive: number; negative: number; neutral: number; satisfaction_score: number | null; aspects_identified: number; new_feedbacks: number }
export interface AspectRow { aspect: string; mentions: number; positive: number; negative: number; neutral: number; score: number | null }
export interface AspectEvo { aspect: string; previous_score: number | null; current_score: number | null; delta: number | null; trend: string; mentions: number }
export interface TrendPoint { date: string; positive: number; negative: number; neutral: number; total: number; score: number }
export interface FeedbackRow {
  id: number; text: string; cleaned_text: string | null; date: string; source: string; language: string | null; rating: number | null; status: string;
  sentiment: string | null; confidence: number | null; aspects: { aspect: string; sentiment: string; confidence: number; evidence: string | null }[];
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface ImportJob { id: number; filename: string; type: string; status: string; total_rows: number; imported: number; duplicates: number; rejected: number; created_at: string; finished_at: string | null; report?: any }
export interface Reco { id: number; aspect: string | null; kind: string; problem: string; evidence: Record<string, number | null>; priority: string; action: string; period_start: string | null; period_end: string | null; created_at: string }
export interface Alert { type: string; severity: string; message: string; aspect?: string; evidence: Record<string, number> }
export interface Topic { id: number; label: string; keywords: string[]; size: number; negative_ratio: number | null }
export interface ModelInfo { task: string; name: string; version: string; status: string; weights_present: boolean; metrics: Record<string, unknown> | null; trained_at: string | null }
