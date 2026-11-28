import { Menu, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { cn } from "@/utils/cn";

export interface NavItem { to: string; label: string; icon: ReactNode; end?: boolean }

export function Shell({ nav, header, footer, tone, children }: { nav: NavItem[]; header: ReactNode; footer: ReactNode; tone: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const side = (
    <div className="flex h-full flex-col bg-ink px-3 py-4">
      <div className="mb-6 flex items-center justify-between px-2"><Logo light />
        <button className="text-indigo-200 lg:hidden" onClick={() => setOpen(false)} aria-label="Fermer le menu"><X className="h-5 w-5" /></button></div>
      <p className="mb-2 px-3 text-xs text-indigo-300/70">{tone}</p>
      <nav className="flex-1 space-y-0.5" aria-label="Navigation principale">
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} onClick={() => setOpen(false)}
            className={({ isActive }) => cn("flex items-center gap-3 rounded-md px-3 py-2 text-sm text-indigo-100/80 transition-colors hover:bg-ink-soft hover:text-white", isActive && "bg-brand text-white hover:bg-brand")}>
            {n.icon}{n.label}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-ink-line pt-3">{footer}</div>
    </div>
  );
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[250px_1fr]">
      <aside className="sticky top-0 hidden h-screen lg:block">{side}</aside>
      {open && <div className="fixed inset-0 z-40 lg:hidden"><div className="absolute inset-0 bg-ink/60" onClick={() => setOpen(false)} /><div className="absolute inset-y-0 left-0 w-[260px]">{side}</div></div>}
      <div className="min-w-0">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <button className="rounded p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden" onClick={() => setOpen(true)} aria-label="Ouvrir le menu"><Menu className="h-5 w-5" /></button>
          {header}
        </header>
        <main className="mx-auto max-w-[1520px] px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
