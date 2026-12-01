import * as Dialog from "@radix-ui/react-dialog";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, Inbox, Loader2, X } from "lucide-react";
import * as React from "react";
import { cn } from "@/utils/cn";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-md text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  {
    variants: {
      variant: {
        default: "bg-brand text-white hover:bg-brand-dark",
        outline: "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
        ghost: "text-slate-600 hover:bg-slate-100",
        danger: "bg-neg text-white hover:bg-red-700",
        soft: "bg-brand-soft text-brand-dark hover:bg-indigo-100",
      },
      size: { default: "h-9 px-4", sm: "h-8 px-3 text-xs", lg: "h-11 px-6 text-base", icon: "h-9 w-9" },
    },
    defaultVariants: { variant: "default", size: "default" },
  }
);
export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> { asChild?: boolean; loading?: boolean }
export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, asChild, loading, children, disabled, ...p }, ref) => {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp ref={ref} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || loading} {...p}>
      {asChild ? children : <>{loading && <Loader2 className="h-4 w-4 animate-spin" />}{children}</>}
    </Comp>
  );
});
Button.displayName = "Button";

export const Card = ({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) => <div className={cn("card", className)} {...p} />;
export const CardHeader = ({ title, desc, action }: { title: React.ReactNode; desc?: React.ReactNode; action?: React.ReactNode }) => (
  <div className="flex items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
    <div><h3 className="text-[15px] font-semibold">{title}</h3>{desc && <p className="mt-0.5 text-xs text-slate-500">{desc}</p>}</div>{action}
  </div>
);

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => <input ref={ref} className={cn("field", className)} {...p} />);
Input.displayName = "Input";
export const Textarea = ({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea className={cn("field min-h-[84px]", className)} {...p} />;
export const Select = ({ className, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) => <select className={cn("field pr-8", className)} {...p} />;

export function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      {children}
      {hint && !error && <span className="block text-xs text-slate-500">{hint}</span>}
      {error && <span className="block text-xs text-neg">{error}</span>}
    </label>
  );
}

const badgeTone: Record<string, string> = {
  positive: "bg-pos-soft text-pos", negative: "bg-neg-soft text-neg", neutral: "bg-neu-soft text-slate-600",
  brand: "bg-brand-soft text-brand-dark", warn: "bg-warn-soft text-warn", gray: "bg-slate-100 text-slate-600",
};
export const Badge = ({ tone = "gray", className, ...p }: React.HTMLAttributes<HTMLSpanElement> & { tone?: string }) => (
  <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", badgeTone[tone] || badgeTone.gray, className)} {...p} />
);
export const statusTone = (s: string) => ({ completed: "positive", analyzed: "positive", ok: "positive", active: "positive", connected: "positive", failed: "negative", error: "negative", down: "negative", expired: "negative", processing: "warn", running: "warn", syncing: "warn", pending: "warn", baseline: "warn", trained: "positive", not_configured: "gray", not_connected: "gray", fit_on_demand: "brand" } as Record<string, string>)[s] || "gray";

export const Spinner = ({ label = "Chargement…" }: { label?: string }) => (
  <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500" role="status"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>
);
export const EmptyState = ({ title, desc, action, icon }: { title: string; desc?: string; action?: React.ReactNode; icon?: React.ReactNode }) => (
  <div className="flex flex-col items-center gap-2 px-6 py-14 text-center">
    <div className="rounded-full bg-slate-100 p-3 text-slate-400">{icon || <Inbox className="h-5 w-5" />}</div>
    <p className="font-medium text-slate-700">{title}</p>
    {desc && <p className="max-w-sm text-sm text-slate-500">{desc}</p>}
    {action && <div className="mt-2">{action}</div>}
  </div>
);
export const ErrorBox = ({ message }: { message: string }) => (
  <div className="flex items-start gap-2 rounded-md border border-neg/30 bg-neg-soft px-3 py-2 text-sm text-neg" role="alert"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{message}</div>
);
export const PageHeader = ({ title, desc, actions }: { title: string; desc?: string; actions?: React.ReactNode }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
    <div><h1 className="text-2xl font-semibold">{title}</h1>{desc && <p className="mt-1 text-sm text-slate-500">{desc}</p>}</div>{actions}
  </div>
);

export function Modal({ open, onOpenChange, title, children, wide }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-ink/50" />
        <Dialog.Content className={cn("fixed left-1/2 top-1/2 z-50 max-h-[88vh] w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-xl bg-white p-6 shadow-xl", wide ? "max-w-3xl" : "max-w-lg")}>
          <div className="mb-4 flex items-center justify-between">
            <Dialog.Title className="font-display text-lg font-semibold text-ink">{title}</Dialog.Title>
            <Dialog.Close className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Fermer"><X className="h-4 w-4" /></Dialog.Close>
          </div>
          <Dialog.Description className="sr-only">{title}</Dialog.Description>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Stat({ label, value, sub, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "pos" | "neg" | "neu" | "brand" }) {
  const c = { pos: "text-pos", neg: "text-neg", neu: "text-slate-500", brand: "text-brand" }[tone || "brand"];
  return (
    <Card className="p-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={cn("mt-1.5 font-display text-[28px] font-semibold leading-none tabular-nums", tone ? c : "text-ink")}>{value}</p>
      {sub && <p className="mt-1.5 text-xs text-slate-500">{sub}</p>}
    </Card>
  );
}

export function SentimentBadge({ s }: { s: string | null }) {
  if (!s) return <Badge>—</Badge>;
  return <Badge tone={s}>{({ positive: "Positif", negative: "Négatif", neutral: "Neutre" } as Record<string, string>)[s]}</Badge>;
}

export function Table({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("overflow-x-auto", className)}><table className="w-full text-left text-sm">{children}</table></div>;
}
export const Th = ({ className, ...p }: React.ThHTMLAttributes<HTMLTableCellElement>) => <th className={cn("whitespace-nowrap border-b border-slate-200 bg-slate-50/70 px-4 py-2.5 text-xs font-semibold text-slate-500", className)} {...p} />;
export const Td = ({ className, ...p }: React.TdHTMLAttributes<HTMLTableCellElement>) => <td className={cn("border-b border-slate-100 px-4 py-3 align-top", className)} {...p} />;

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="mb-5 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cn("whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", value === t.id ? "border-brand text-brand" : "border-transparent text-slate-500 hover:text-slate-800")}>{t.label}</button>
      ))}
    </div>
  );
}

export function Pager({ page, pageSize, total, onChange }: { page: number; pageSize: number; total: number; onChange: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
      <span>{total} résultat{total > 1 ? "s" : ""}</span>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => onChange(page - 1)}>Précédent</Button>
        <span className="tabular-nums">{page} / {pages}</span>
        <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => onChange(page + 1)}>Suivant</Button>
      </div>
    </div>
  );
}
