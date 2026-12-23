import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Database,
  Lightbulb,
  History,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  Plug,
  Settings,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import { CompanyLogo } from "@/components/CompanyLogo";
import { Badge } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { get, post } from "@/services/api";
import { fmtDateTime } from "@/utils/format";
import { Shell, type NavItem } from "./Shell";

const NAV: NavItem[] = [
  {
    to: "/app",
    label: "Vue d'ensemble",
    icon: <LayoutDashboard className="h-4 w-4" />,
    end: true,
  },
  {
    to: "/app/feedbacks",
    label: "Avis clients",
    icon: <MessageSquareText className="h-4 w-4" />,
  },
  {
    to: "/app/data-sources",
    label: "Sources de données",
    icon: <Database className="h-4 w-4" />,
  },
  {
    to: "/app/connectors",
    label: "Intégrations",
    icon: <Plug className="h-4 w-4" />,
  },
  {
    to: "/app/recommendations",
    label: "Recommandations",
    icon: <Lightbulb className="h-4 w-4" />,
  },
  {
    to: "/app/history",
    label: "Historique des imports",
    icon: <History className="h-4 w-4" />,
  },
  {
    to: "/app/settings",
    label: "Paramètres",
    icon: <Settings className="h-4 w-4" />,
  },
];

interface Notif {
  id: number;
  title: string;
  body: string | null;
  level: string;
  read: boolean;
  created_at: string;
}

function Bell_() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);

  const { data } = useQuery({
    queryKey: ["notifs"],
    queryFn: () => get<Notif[]>("/companies/notifications"),
    refetchInterval: 30000,
  });

  const unread = data?.filter((n) => !n.read).length || 0;
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };

    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };

    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);

    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  return (
    <div className="relative" ref={box}>
      <button
        className="relative rounded-md p-2 text-slate-600 hover:bg-slate-100"
        aria-label="Notifications"
        onClick={() => setOpen(!open)}
      >
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-neg" />
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-80 rounded-xl border border-slate-200 bg-white shadow-lg">
          <div className="flex items-center justify-between border-b px-4 py-2.5 text-sm font-medium">
            Notifications
            {unread > 0 && (
              <button
                className="text-xs text-brand"
                onClick={async () => {
                  await post("/companies/notifications/read");
                  qc.invalidateQueries({ queryKey: ["notifs"] });
                }}
              >
                Tout marquer comme lu
              </button>
            )}
          </div>

          <ul className="max-h-80 overflow-auto">
            {!data?.length && (
              <li className="px-4 py-6 text-center text-sm text-slate-500">
                Aucune notification
              </li>
            )}

            {data?.map((n) => (
              <li
                key={n.id}
                className="border-b border-slate-100 px-4 py-2.5 text-sm last:border-0"
              >
                <div className="flex items-center gap-2">
                  <span className={n.read ? "text-slate-600" : "font-medium"}>
                    {n.title}
                  </span>
                  {n.level === "warning" && (
                    <Badge tone="warn">Important</Badge>
                  )}
                </div>

                {n.body && <p className="text-xs text-slate-500">{n.body}</p>}

                <p className="mt-0.5 text-[11px] text-slate-400">
                  {fmtDateTime(n.created_at)}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function CompanyLayout() {
  const { user, logout } = useAuth();

  return (
    <Shell
      nav={NAV}
      tone="Espace entreprise"
      header={
        <>
          <div className="flex min-w-0 flex-1 items-center gap-2.5">
            <CompanyLogo />
            <p className="truncate text-sm font-medium text-ink">
              {user?.company?.name}
            </p>
          </div>

          <Bell_ />

          <div className="hidden text-right text-xs leading-tight sm:block">
            <p className="font-medium text-slate-700">{user?.full_name}</p>
            <p className="text-slate-500">{user?.role}</p>
          </div>
        </>
      }
      footer={
        <button
          onClick={logout}
          className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm text-indigo-100/80 hover:bg-ink-soft hover:text-white"
        >
          <LogOut className="h-4 w-4" />
          Se déconnecter
        </button>
      }
    >
      <Outlet />
    </Shell>
  );
}
