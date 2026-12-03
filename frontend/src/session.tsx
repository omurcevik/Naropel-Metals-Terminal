import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "./api";
import type { Option } from "./components/ui";

export type Me = { id: number; username: string; full_name: string; role: string; is_admin: boolean; permissions: Record<string, string> };
export type LookupItem = { id: number; list_key: string; value: string; label: string; sort: number; active: boolean };
export type Lookups = Record<string, { title: string; items: LookupItem[] }>;
export type Settings = Record<string, any>;

type Session = {
  me: Me | null;
  ready: boolean;
  login: (u: string, p: string) => Promise<void>;
  logout: () => void;
  can: (module: string, write?: boolean) => boolean;
  lookups: Lookups;
  lookupOptions: (key: string) => Option[];
  reloadLookups: () => Promise<void>;
  settings: Settings;
  reloadSettings: () => Promise<void>;
};

const Ctx = createContext<Session>(null as unknown as Session);
export const useSession = () => useContext(Ctx);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [lookups, setLookups] = useState<Lookups>({});
  const [settings, setSettings] = useState<Settings>({});

  const reloadLookups = useCallback(async () => setLookups(await api.get("/lookups")), []);
  const reloadSettings = useCallback(async () => setSettings(await api.get("/settings")), []);

  const boot = useCallback(async () => {
    if (!getToken()) return setReady(true);
    try {
      setMe(await api.get("/auth/me"));
      await Promise.all([reloadLookups(), reloadSettings()]);
    } catch {
      setToken("");
      setMe(null);
    } finally {
      setReady(true);
    }
  }, [reloadLookups, reloadSettings]);

  useEffect(() => {
    boot();
    const h = () => setMe(null);
    window.addEventListener("naropel:logout", h);
    return () => window.removeEventListener("naropel:logout", h);
  }, [boot]);

  const login = async (username: string, password: string) => {
    const r = await api.post("/auth/login", { username, password });
    setToken(r.token);
    setMe(r.user);
    await Promise.all([reloadLookups(), reloadSettings()]);
  };
  const logout = () => {
    setToken("");
    setMe(null);
  };
  const can = (module: string, write = false) => {
    if (!me) return false;
    if (me.is_admin) return true;
    const lv = me.permissions?.[module] || "none";
    return write ? lv === "write" : lv === "read" || lv === "write";
  };
  const lookupOptions = (key: string) =>
    (lookups[key]?.items || []).filter((x) => x.active).map((x) => ({ value: x.value, label: x.label || x.value }));

  return (
    <Ctx.Provider value={{ me, ready, login, logout, can, lookups, lookupOptions, reloadLookups, settings, reloadSettings }}>
      {children}
    </Ctx.Provider>
  );
}
