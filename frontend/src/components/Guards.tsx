import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { Spinner } from "@/components/ui";

export function RequireCompany() {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (user.is_superadmin) return <Navigate to="/admin" replace />;
  const needsOnboarding = user.company && !user.company.onboarding_done && (user.role === "owner" || user.role === "admin");
  if (needsOnboarding && loc.pathname !== "/app/onboarding") return <Navigate to="/app/onboarding" replace />;
  return <Outlet />;
}
export function RequireAdmin() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace />;
  if (!user.is_superadmin) return <Navigate to="/app" replace />;
  return <Outlet />;
}
export function RequireRole({ min, children }: { min: "admin" | "owner"; children: React.ReactNode }) {
  const { user } = useAuth();
  const rank: Record<string, number> = { analyst: 1, admin: 2, owner: 3 };
  if (!user?.role || rank[user.role] < rank[min]) return <div className="card p-8 text-center text-sm text-slate-500">Vous n'avez pas les permissions nécessaires pour cette page.</div>;
  return <>{children}</>;
}
