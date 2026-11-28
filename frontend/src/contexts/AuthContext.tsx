import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { get, post, TOKEN_KEY } from "@/services/api";
import type { UserInfo } from "@/types";

interface Ctx { user: UserInfo | null; loading: boolean; login: (e: string, p: string) => Promise<UserInfo>; register: (b: object) => Promise<UserInfo>; logout: () => void; refresh: () => Promise<void> }
const AuthCtx = createContext<Ctx>(null as unknown as Ctx);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(!!localStorage.getItem(TOKEN_KEY));

  const refresh = useCallback(async () => {
    if (!localStorage.getItem(TOKEN_KEY)) { setUser(null); setLoading(false); return; }
    try { setUser(await get<UserInfo>("/auth/me")); } catch { localStorage.removeItem(TOKEN_KEY); setUser(null); } finally { setLoading(false); }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const finish = (d: { token: string; user: UserInfo }) => { localStorage.setItem(TOKEN_KEY, d.token); setUser(d.user); return d.user; };
  const login = async (email: string, password: string) => finish(await post("/auth/login", { email, password }));
  const register = async (body: object) => finish(await post("/auth/register", body));
  const logout = () => { localStorage.removeItem(TOKEN_KEY); setUser(null); window.location.href = "/"; };
  return <AuthCtx.Provider value={{ user, loading, login, register, logout, refresh }}>{children}</AuthCtx.Provider>;
}
