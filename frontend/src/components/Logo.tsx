import { cn } from "@/utils/cn";
export function Logo({ className, light }: { className?: string; light?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-display text-[17px] font-semibold", light ? "text-white" : "text-ink", className)}>
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="8" fill="#3846D4" /><path d="M8 9l4.5 14L16 14l3.5 9L24 9" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
      VoC Insight <span className={light ? "text-indigo-300" : "text-brand"}>Morocco</span>
    </span>
  );
}
