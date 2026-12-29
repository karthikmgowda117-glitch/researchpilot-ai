import { useState, useCallback, useMemo } from "react";
import { AuthContext } from "./useAuth";

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem("rp_user");
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState(() => localStorage.getItem("rp_token") || null);

  const login = useCallback((email, accessToken) => {
    const u = { email, name: email.split("@")[0], id: Date.now() };
    setUser(u);
    setToken(accessToken);
    localStorage.setItem("rp_user", JSON.stringify(u));
    localStorage.setItem("rp_token", accessToken);
  }, []);

  const logout = useCallback(() => {
    setUser(null);
    setToken(null);
    localStorage.removeItem("rp_user");
    localStorage.removeItem("rp_token");
  }, []);

  const value = useMemo(
    () => ({ user, token, login, logout, isAuthenticated: !!user }),
    [user, token, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};
