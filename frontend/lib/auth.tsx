"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, NotLoggedIn, type User } from "./api";

// Who is logged in. Loaded once by the app shell; pages use useAuth() to hide what the role
// may not do. The real protection is in the API (auth.py) – hiding is only for a clean UI.
type AuthState = {
  user: User | null;
  isAdmin: boolean;
  loading: boolean;
  reload: () => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthState>({
  user: null,
  isAdmin: false,
  loading: true,
  reload: async () => {},
  logout: async () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    try {
      setUser(await api.me());
    } catch (e) {
      if (!(e instanceof NotLoggedIn)) console.error(e);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  const logout = useCallback(async () => {
    await api.logout().catch(() => {});
    setUser(null);
    window.location.href = "/login";
  }, []);

  return (
    <AuthContext.Provider value={{ user, isAdmin: user?.role === "admin", loading, reload, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

export const ROLE_LABELS = { admin: "Administrator", reviewer: "Sachbearbeiter" } as const;
