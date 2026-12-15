import React, { useState } from 'react';
import axios from 'axios';
import { KeyRound, Languages, Loader2, LogOut, Mail, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';
import { isSupabaseClientConfigured } from '../infrastructure/auth/supabaseAuth';

export const LoginGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const {
    loading,
    config,
    principal,
    forbiddenEmail,
    loginWithPassword,
    sendMagicLink,
    loginWithApiKey,
    signOut,
  } = useAuth();
  const { language, setLanguage, t } = useLanguage();

  const defaultTab: 'owner' | 'apikey' =
    config && !config.supabase_login_enabled && config.api_key_enabled ? 'apikey' : 'owner';
  const [activeTab, setActiveTab] = useState<'owner' | 'apikey' | null>(null);
  const tab = activeTab ?? defaultTab;

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [magicSent, setMagicSent] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="flex items-center gap-3 text-slate-600 text-sm font-mono">
          <Loader2 className="w-5 h-5 animate-spin text-indigo-600" />
          <span>{t.auth.checkingSession}</span>
        </div>
      </div>
    );
  }

  // Pass through if auth is not required (pure local dev without secrets) or already authenticated
  if (!config?.login_required || principal) {
    return <>{children}</>;
  }

  const supabaseReady = isSupabaseClientConfigured();

  const handleOwnerSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setMagicSent(false);
    setSubmitting(true);
    try {
      await loginWithPassword(email, password);
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 403) {
        setErrorMsg(t.auth.forbiddenOwner);
      } else if (err instanceof Error && err.message === 'SUPABASE_ENV_MISSING') {
        setErrorMsg(t.auth.supabaseEnvMissing);
      } else if (err instanceof Error) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg('Login failed');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleMagicLink = async () => {
    if (!email.trim()) return;
    setErrorMsg(null);
    setMagicSent(false);
    setSubmitting(true);
    try {
      await sendMagicLink(email);
      setMagicSent(true);
    } catch (err) {
      if (err instanceof Error && err.message === 'SUPABASE_ENV_MISSING') {
        setErrorMsg(t.auth.supabaseEnvMissing);
      } else if (err instanceof Error) {
        setErrorMsg(err.message);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleApiKeySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await loginWithApiKey(apiKey);
    } catch {
      setErrorMsg(t.auth.invalidApiKey);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white border border-slate-200 rounded-2xl shadow-lg p-6 space-y-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-xs">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="text-xs font-mono font-bold text-indigo-600">
                {t.header.brandName}
              </div>
              <h1 className="text-lg font-bold text-slate-900">{t.auth.title}</h1>
            </div>
          </div>

          <div className="flex items-center bg-slate-100 p-1 rounded-lg border border-slate-200 text-xs font-mono">
            <Languages className="w-3.5 h-3.5 text-slate-500 ml-1 mr-1" />
            <button
              type="button"
              onClick={() => setLanguage('id')}
              className={`px-2 py-0.5 rounded text-[11px] font-bold cursor-pointer ${
                language === 'id' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-500'
              }`}
            >
              ID
            </button>
            <button
              type="button"
              onClick={() => setLanguage('en')}
              className={`px-2 py-0.5 rounded text-[11px] font-bold cursor-pointer ${
                language === 'en' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-500'
              }`}
            >
              EN
            </button>
          </div>
        </div>

        <p className="text-xs text-slate-600 leading-relaxed">{t.auth.subtitle}</p>

        <div className="grid grid-cols-2 gap-1.5 bg-slate-100 p-1 rounded-xl border border-slate-200 text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setActiveTab('owner');
              setErrorMsg(null);
            }}
            className={`flex items-center justify-center gap-1.5 py-2 rounded-lg transition-all cursor-pointer ${
              tab === 'owner' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-600'
            }`}
          >
            <Mail className="w-3.5 h-3.5" />
            <span>{t.auth.tabOwner}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab('apikey');
              setErrorMsg(null);
            }}
            className={`flex items-center justify-center gap-1.5 py-2 rounded-lg transition-all cursor-pointer ${
              tab === 'apikey' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-600'
            }`}
          >
            <KeyRound className="w-3.5 h-3.5" />
            <span>{t.auth.tabApiKey}</span>
          </button>
        </div>

        {(errorMsg || forbiddenEmail) && (
          <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-800 flex items-start justify-between gap-2">
            <span>{errorMsg || t.auth.forbiddenOwner}</span>
            {forbiddenEmail && (
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex items-center gap-1 font-bold text-rose-700 hover:underline shrink-0 cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" />
                {t.auth.signOut}
              </button>
            )}
          </div>
        )}

        {magicSent && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-800">
            {t.auth.magicLinkSent}
          </div>
        )}

        {tab === 'owner' ? (
          <form onSubmit={(e) => void handleOwnerSubmit(e)} className="space-y-3.5">
            {!config.supabase_login_enabled && (
              <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
                {t.auth.ownerNotConfigured}
              </div>
            )}
            {!supabaseReady && (
              <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
                {t.auth.supabaseEnvMissing}
              </div>
            )}
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                {t.auth.emailLabel}
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder={t.auth.emailPlaceholder}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                {t.auth.passwordLabel}
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t.auth.passwordPlaceholder}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col gap-2 pt-1">
              <button
                type="submit"
                disabled={submitting || !config.supabase_login_enabled || !supabaseReady}
                className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold text-xs py-2.5 rounded-lg transition-all cursor-pointer"
              >
                {submitting ? t.auth.signingInBtn : t.auth.signInBtn}
              </button>
              <button
                type="button"
                disabled={
                  submitting || !email.trim() || !config.supabase_login_enabled || !supabaseReady
                }
                onClick={() => void handleMagicLink()}
                className="w-full bg-slate-100 hover:bg-slate-200 disabled:opacity-50 text-slate-700 font-semibold text-xs py-2 rounded-lg transition-all cursor-pointer"
              >
                {t.auth.magicLinkBtn}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={(e) => void handleApiKeySubmit(e)} className="space-y-3.5">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                {t.auth.apiKeyLabel}
              </label>
              <input
                type="password"
                required
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={t.auth.apiKeyPlaceholder}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <p className="text-[11px] text-slate-500 mt-1.5">{t.auth.apiKeyHint}</p>
            </div>
            <button
              type="submit"
              disabled={submitting || !apiKey.trim()}
              className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold text-xs py-2.5 rounded-lg transition-all cursor-pointer"
            >
              {submitting ? t.auth.signingInBtn : t.auth.signInBtn}
            </button>
          </form>
        )}
      </div>
    </div>
  );
};
