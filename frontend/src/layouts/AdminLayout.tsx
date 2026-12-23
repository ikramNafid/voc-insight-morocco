import {
  Activity,
  Building2,
  Cpu,
  LayoutDashboard,
  LogOut,
  ScrollText,
} from "lucide-react";
import { Outlet } from "react-router-dom";
import { Badge } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { Shell, type NavItem } from "./Shell";

const NAV: NavItem[] = [
  {
    to: "/admin",
    label: "Vue d'ensemble",
    icon: <LayoutDashboard className="h-4 w-4" />,
    end: true,
  },
  {
    to: "/admin/companies",
    label: "Entreprises",
    icon: <Building2 className="h-4 w-4" />,
  },
  {
    to: "/admin/monitoring",
    label: "Monitoring",
    icon: <Activity className="h-4 w-4" />,
  },
  { to: "/admin/models", label: "Modèles", icon: <Cpu className="h-4 w-4" /> },
  {
    to: "/admin/audit",
    label: "Logs & audit",
    icon: <ScrollText className="h-4 w-4" />,
  },
];

export default function AdminLayout() {
  const { user, logout } = useAuth();

  return (
    <Shell
      nav={NAV}
      tone="Super Admin"
      header={
        <>
          <div className="flex-1">
            <Badge tone="brand">Administration</Badge>
          </div>
          <p className="text-sm text-slate-600">{user?.email}</p>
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
