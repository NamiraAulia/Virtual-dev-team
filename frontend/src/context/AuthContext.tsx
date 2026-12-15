import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import axios from 'axios';
import { api, type AuthConfigResponse, type WhoAmIResponse } from '../api/client';
import {
  clearAllAuthSessions,
  consumeMagicLinkHash,
  sendSupabaseMagicLink,
  setSessionApiKey,
  signInWithSupabasePassword,
} from '../infrastructure/auth/supabaseAuth';

interface AuthContextValue {
  loading: boolean;
  config: AuthConfigResponse | null;
  principal: WhoAmIResponse | null;
  forbiddenEmail: boolean;
  loginWithPassword: (email: string, password: string) => Promise<void>;
  sendMagicLink: (email: string) => Promise<void>;
  loginWithApiKey: (apiKey: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [loading, setLoading] = useState(true);
  const [config, setConfig] = useState<AuthConfigResponse | null>(null);
  const [principal, setPrincipal] = useState<WhoAmIResponse | null>(null);
  const [forbiddenEmail, setForbiddenEmail] = useState(false);

  const refreshWhoAmI = useCallback(async () => {
    try {
      const me = await api.getWhoAmI();
      setPrincipal(me);
      setForbiddenEmail(false);
    } catch (err) {
      setPrincipal(null);
      if (axios.isAxiosError(err) && err.response?.status === 403) {
        setForbiddenEmail(true);
      } else {
        setForbiddenEmail(false);
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      consumeMagicLinkHash();
      try {
        const cfg = await api.getAuthConfig();
        if (!active) return;
        setConfig(cfg);
        await refreshWhoAmI();
      } catch {
        // Backend offline — let main dashboard render its offline state if dev mode
        if (active) {
          setConfig(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void bootstrap();

    const handleUnauthorized = () => {
      setPrincipal(null);
    };
    window.addEventListener('patchops:unauthorized', handleUnauthorized);
    return () => {
      active = false;
      window.removeEventListener('patchops:unauthorized', handleUnauthorized);
    };
  }, [refreshWhoAmI]);

  const loginWithPassword = useCallback(
    async (email: string, password: string) => {
      await signInWithSupabasePassword(email, password);
      const me = await api.getWhoAmI();
      setPrincipal(me);
      setForbiddenEmail(false);
    },
    [],
  );

  const sendMagicLink = useCallback(async (email: string) => {
    await sendSupabaseMagicLink(email);
  }, []);

  const loginWithApiKey = useCallback(async (apiKey: string) => {
    setSessionApiKey(apiKey);
    try {
      const me = await api.getWhoAmI();
      setPrincipal(me);
      setForbiddenEmail(false);
    } catch (err) {
      setSessionApiKey(null);
      throw err;
    }
  }, []);

  const signOut = useCallback(async () => {
    await clearAllAuthSessions();
    setPrincipal(null);
    setForbiddenEmail(false);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        loading,
        config,
        principal,
        forbiddenEmail,
        loginWithPassword,
        sendMagicLink,
        loginWithApiKey,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = (): AuthContextValue => {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
};
