export const fmtDate = (d?: string | null) => (d ? new Date(d).toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" }) : "—");
export const fmtDateTime = (d?: string | null) => (d ? new Date(d).toLocaleString("fr-FR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
export const pct = (n: number, t: number) => (t ? Math.round((n / t) * 100) : 0);
export const LANG_LABEL: Record<string, string> = { darija: "Darija", arabizi: "Arabizi", arabic: "Arabe", french: "Français", english: "Anglais", mixed: "Mixte", unknown: "Inconnue" };
export const SOURCE_LABEL: Record<string, string> = { manual: "Import manuel", google_maps: "Google Maps", facebook: "Facebook", instagram: "Instagram", tiktok: "TikTok", apify_google_maps: "Google Maps (Apify)" };
export const SENT_LABEL: Record<string, string> = { positive: "Positif", negative: "Négatif", neutral: "Neutre" };
export const SENT_COLOR: Record<string, string> = { positive: "#16946B", negative: "#D43F5A", neutral: "#7A8499" };
export const isArabic = (s: string) => /[\u0600-\u06FF]/.test(s);
export function errMsg(e: unknown): string {
  const anyE = e as { response?: { data?: { detail?: unknown } }; message?: string };
  const d = anyE?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x: { msg?: string }) => (x.msg || "").replace("Value error, ", "")).join(" · ");
  return anyE?.message || "Une erreur est survenue";
}
