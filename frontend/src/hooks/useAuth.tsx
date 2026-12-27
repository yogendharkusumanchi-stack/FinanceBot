import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import {
  authApi,
  clearStoredSession,
  getStoredToken,
  getStoredUser,
  setStoredSession,
} from '../services/api';
import type { User } from '../types';

interface AuthContextValue {
  user: User | null;
  token: string | null;
  initializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName?: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
  updateUser: (user: User) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [user, setUser] = useState<User | null>(() => getStoredUser());
  const [initializing, setInitializing] = useState<boolean>(true);

  const logout = useCallback(() => {
    clearStoredSession();
    setToken(null);
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const currentToken = getStoredToken();
    if (!currentToken) {
      logout();
      return;
    }
    const fresh = await authApi.me();
    setStoredSession(currentToken, fresh);
    setUser(fresh);
  }, [logout]);

  useEffect(() => {
    let active = true;
    async function verify() {
      const storedToken = getStoredToken();
      if (!storedToken) {
        if (active) setInitializing(false);
        return;
      }
      try {
        const fresh = await authApi.me();
        if (active && getStoredToken() === storedToken) {
          setStoredSession(storedToken, fresh);
          setToken(storedToken);
          setUser(fresh);
        }
      } catch {
        if (active && getStoredToken() === storedToken) {
          logout();
        }
      } finally {
        if (active) setInitializing(false);
      }
    }
    verify();

    const handleUnauthorized = () => logout();
    window.addEventListener('ledgerlens:unauthorized', handleUnauthorized);
    return () => {
      active = false;
      window.removeEventListener('ledgerlens:unauthorized', handleUnauthorized);
    };
  }, [logout]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await authApi.login(email, password);
    setStoredSession(res.access_token, res.user);
    setToken(res.access_token);
    setUser(res.user);
  }, []);

  const register = useCallback(async (email: string, password: string, fullName?: string) => {
    const res = await authApi.register(email, password, fullName);
    setStoredSession(res.access_token, res.user);
    setToken(res.access_token);
    setUser(res.user);
  }, []);

  const updateUser = useCallback(
    (nextUser: User) => {
      const currentToken = token || getStoredToken();
      if (currentToken) {
        setStoredSession(currentToken, nextUser);
      }
      setUser(nextUser);
    },
    [token]
  );

  return (
    <AuthContext.Provider
      value={{ user, token, initializing, login, register, logout, refreshUser, updateUser }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
