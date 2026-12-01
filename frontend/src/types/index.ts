export interface UserInfo {
  id: number; email: string; full_name: string; is_superadmin: boolean; role: string | null;
  company: { id: number; name: string; onboarding_done: boolean; brand_colors?: { primary?: string } | null; logo: boolean } | null;
}
export interface Kpis { total: number; analyzed: number; positive: number; negative: number; neutral: number; satisfaction_score: number | null; aspects_identified: number; new_feedbacks: number }
export interface AspectRow { aspect: string; mentions: number; positive: number; negative: number; neutral: number; score: number | null }
export interface AspectEvo { aspect: string; previous_score: number | null; current_score: number | null; delta: number | null; trend: string; mentions: number }
export interface TrendPoint { date: string; positive: number; negative: number; neutral: number; total: number; score: number }
export interface FeedbackLocation { id: number; title: string; address: string | null }
export interface FeedbackRow {
  id: number; text: string; cleaned_text: string | null; date: string; source: string; language: string | null; rating: number | null; status: string;
  author: string | null; external_id: string | null; business_id: string | null; location: FeedbackLocation | null;
  owner_reply: string | null; owner_reply_at: string | null;
  sentiment: string | null; confidence: number | null; aspects: { aspect: string; sentiment: string; confidence: number; evidence: string | null }[];
}
export interface ReviewLocation { id: number; title: string; address: string | null; reviews: number }
export interface SyncRun {
  id: number; status: string; total_fetched: number; imported: number; updated: number; duplicates: number;
  error: string | null; report: Record<string, unknown> | null; location_titles: string[];
  started_at: string; finished_at: string | null;
}
export interface GoogleLocation { id: number; external_id: string; account_id: string | null; title: string; address: string | null; is_selected: boolean }
export interface GoogleLocationsResponse { locations: GoogleLocation[]; accounts: number }
export interface ConnectorSummary {
  kind: string; label: string; status: string; scopes: string[]; required_env: string[]; missing_env: string[]; docs: string;
  credentials_configured: boolean; sync_implemented: boolean; oauth_available: boolean; oauth_redirect_uri: string | null;
  connected: boolean;
  locations_count: number; selected_count: number; last_sync: SyncRun | null; last_sync_at: string | null; note: string;
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface ImportJob { id: number; filename: string; type: string; status: string; total_rows: number; imported: number; duplicates: number; rejected: number; created_at: string; finished_at: string | null; report?: any }
export interface Reco { id: number; aspect: string | null; kind: string; problem: string; evidence: Record<string, number | null>; priority: string; action: string; period_start: string | null; period_end: string | null; created_at: string }
export interface Alert { type: string; severity: string; message: string; aspect?: string; evidence: Record<string, number> }
export interface Topic { id: number; label: string; keywords: string[]; size: number; negative_ratio: number | null }
export interface ModelInfo { task: string; name: string; version: string; status: string; weights_present: boolean; metrics: Record<string, unknown> | null; trained_at: string | null }

export interface GooglePlacesStatus {
  kind: "google_places";
  label: string;
  configured: boolean;
  credentials_configured: boolean;
  status: "configured" | "not_configured";
  missing_env: string[];
  mode: "api_key";
  docs: string;
  attribution_required: boolean;
  max_reviews_per_place: number;
  storage_policy: "temporary_consultation";
  selected_place_id: string | null;
}

export interface GooglePlaceAuthor {
  displayName: string | null;
  uri: string | null;
  photoUri: string | null;
}

export interface GooglePlaceReview {
  rating: number | null;
  text: string | null;
  language_code: string | null;
  publish_time: string | null;
  relative_publish_time: string | null;
  author_name: string | null;
  author_uri: string | null;
  author_photo_uri: string | null;
  google_maps_uri: string | null;
  flag_content_uri: string | null;
  review_name: string | null;
}

export interface GooglePlaceResult {
  place_id: string;
  name: string | null;
  address: string | null;
  rating: number | null;
  user_rating_count: number | null;
  google_maps_uri: string | null;
}

export interface GooglePlaceDetails extends GooglePlaceResult {
  reviews: GooglePlaceReview[];
  reviews_count: number;
}

export interface ApifyStatus {
  kind: "apify";
  label: string;
  configured: boolean;
  status: "configured" | "not_configured";
  missing_env: string[];
  actor_id: string;
  rights_acknowledged: boolean;
  collection_enabled: boolean;
  storage_policy: string;
  last_run: ApifyRun | null;
  docs: string;
  rights_notice: string;
}

export interface ApifyRun {
  run_id: string;
  status: string;
  dataset_id?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  actor_id?: string | null;
}

export interface ApifyReview {
  review_text: string | null;
  rating: number | null;
  review_date: string | null;
  author: string | null;
  source: string;
  external_review_id: string | null;
  business_name: string | null;
  place_id?: string | null;
  review_url?: string | null;
}
