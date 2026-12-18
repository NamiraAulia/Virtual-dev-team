import React, { useState } from 'react';
import axios from 'axios';
import { Eye, EyeOff, KeyRound, Languages, Loader2, LogIn, LogOut, Mail, ShieldCheck } from 'lucide-react';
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
  const [showPassword, setShowPassword] = useState(false);
  const [apiKey, setApiKey] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [magicSent, setMagicSent] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (loading) {
    return (
      <div className="min-h-screen bg-light-surface pixel-checker flex items-center justify-center p-6">
        <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant pixel-shadow px-5 py-3 flex items-center gap-3 text-light-on-surface text-sm font-code">
          <Loader2 className="w-5 h-5 animate-spin text-light-primary" />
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
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body pixel-checker flex flex-col justify-between p-6">
      {/* Top Minimal Bar: Brand + ID/EN Switcher */}
      <header className="max-w-5xl w-full mx-auto flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 bg-light-primary text-light-on-primary border-2 border-light-outline-variant pixel-shadow flex items-center justify-center">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <span className="font-headline text-headline-md text-light-on-surface">
            {t.header.brandName}
          </span>
        </div>

        <div className="flex items-center bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow p-1 font-label text-label-sm">
          <Languages className="w-3.5 h-3.5 text-light-on-surface-variant ml-1.5 mr-1.5" />
          <button
            type="button"
            onClick={() => setLanguage('id')}
            className={`px-2.5 py-1 transition-colors cursor-pointer ${
              language === 'id'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
          >
            ID
          </button>
          <button
            type="button"
            onClick={() => setLanguage('en')}
            className={`px-2.5 py-1 transition-colors cursor-pointer ${
              language === 'en'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
          >
            EN
          </button>
        </div>
      </header>

      {/* Centered Owner Login Card */}
      <main className="flex-1 flex items-center justify-center py-8">
        <section className="w-full max-w-md bg-light-surface-container-lowest border-2 border-light-outline-variant pixel-shadow-lg p-7 flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <div className="inline-flex items-center gap-2 self-start bg-light-secondary-container text-light-on-secondary-container border border-light-outline-variant px-3 py-1 font-code text-code-sm">
              {t.header.brandName} · Plan-First Studio
            </div>
            <h1 className="font-headline text-headline-lg text-light-on-surface">
              {t.auth.title}
            </h1>
            <p className="font-body text-body-md text-light-on-surface-variant">
              {t.auth.subtitle}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-1.5 bg-light-surface-container border border-light-outline-variant p-1 font-label text-label-sm">
            <button
              type="button"
              onClick={() => {
                setActiveTab('owner');
                setErrorMsg(null);
              }}
              className={`flex items-center justify-center gap-1.5 py-2 transition-colors cursor-pointer ${
                tab === 'owner'
                  ? 'bg-light-surface-container-lowest text-light-primary border border-light-outline-variant'
                  : 'text-light-on-surface-variant hover:text-light-on-surface'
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
              className={`flex items-center justify-center gap-1.5 py-2 transition-colors cursor-pointer ${
                tab === 'apikey'
                  ? 'bg-light-surface-container-lowest text-light-primary border border-light-outline-variant'
                  : 'text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>{t.auth.tabApiKey}</span>
            </button>
          </div>

          {(errorMsg || forbiddenEmail) && (
            <div className="bg-light-error-container border border-light-error p-3 text-xs text-light-on-error-container flex items-start justify-between gap-2">
              <span>{errorMsg || t.auth.forbiddenOwner}</span>
              {forbiddenEmail && (
                <button
                  type="button"
                  onClick={() => void signOut()}
                  className="inline-flex items-center gap-1 font-bold text-light-error hover:underline shrink-0 cursor-pointer"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  {t.auth.signOut}
                </button>
              )}
            </div>
          )}

          {magicSent && (
            <div className="bg-success-container border border-success p-3 text-xs text-on-success-container">
              {t.auth.magicLinkSent}
            </div>
          )}

          {tab === 'owner' ? (
            <form onSubmit={(e) => void handleOwnerSubmit(e)} className="flex flex-col gap-4">
              {!config.supabase_login_enabled && (
                <div className="bg-warning-container border border-warning p-3 text-xs text-on-warning-container">
                  {t.auth.ownerNotConfigured}
                </div>
              )}
              {!supabaseReady && (
                <div className="bg-warning-container border border-warning p-3 text-xs text-on-warning-container">
                  {t.auth.supabaseEnvMissing}
                </div>
              )}
              <div className="flex flex-col gap-1.5">
                <label className="font-label text-label-sm text-light-on-surface">
                  {t.auth.emailLabel}
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={t.auth.emailPlaceholder}
                  className="bg-light-surface-container-low border border-light-outline-variant px-3.5 py-2.5 font-body text-body-md text-light-on-surface focus:outline-none focus:border-light-primary"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <label className="font-label text-label-sm text-light-on-surface">
                  {t.auth.passwordLabel}
                </label>
                <div className="relative flex items-center">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={t.auth.passwordPlaceholder}
                    className="w-full bg-light-surface-container-low border border-light-outline-variant pl-3.5 pr-11 py-2.5 font-body text-body-md text-light-on-surface focus:outline-none focus:border-light-primary"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-2.5 text-light-on-surface-variant hover:text-light-on-surface p-1 cursor-pointer"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div className="bg-light-surface-container border border-light-outline-variant p-3 flex items-center gap-2.5">
                <ShieldCheck className="w-4 h-4 text-light-tertiary shrink-0" />
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  {t.sidebar.guardedAutonomy}
                </p>
              </div>

              <div className="flex flex-col gap-2 pt-1">
                <button
                  type="submit"
                  disabled={submitting || !config.supabase_login_enabled || !supabaseReady}
                  className="w-full inline-flex items-center justify-center gap-2 bg-light-primary hover:bg-light-primary-container disabled:opacity-50 text-light-on-primary border border-light-outline-variant pixel-shadow px-5 py-2.5 font-label text-label-lg transition-colors cursor-pointer"
                >
                  <LogIn className="w-4 h-4" />
                  <span>{submitting ? t.auth.signingInBtn : t.auth.signInBtn}</span>
                </button>
                <button
                  type="button"
                  disabled={
                    submitting || !email.trim() || !config.supabase_login_enabled || !supabaseReady
                  }
                  onClick={() => void handleMagicLink()}
                  className="w-full bg-light-surface-container-low hover:bg-light-surface-container disabled:opacity-50 text-light-on-surface border border-light-outline-variant font-label text-label-sm py-2 transition-colors cursor-pointer"
                >
                  {t.auth.magicLinkBtn}
                </button>
              </div>
            </form>
          ) : (
            <form onSubmit={(e) => void handleApiKeySubmit(e)} className="flex flex-col gap-4">
              <div className="flex flex-col gap-1.5">
                <label className="font-label text-label-sm text-light-on-surface">
                  {t.auth.apiKeyLabel}
                </label>
                <input
                  type="password"
                  required
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={t.auth.apiKeyPlaceholder}
                  className="w-full bg-light-surface-container-low border border-light-outline-variant px-3.5 py-2.5 font-code text-code-sm text-light-on-surface focus:outline-none focus:border-light-primary"
                />
                <p className="font-body text-body-sm text-light-on-surface-variant mt-1">
                  {t.auth.apiKeyHint}
                </p>
              </div>
              <button
                type="submit"
                disabled={submitting || !apiKey.trim()}
                className="w-full inline-flex items-center justify-center gap-2 bg-light-primary hover:bg-light-primary-container disabled:opacity-50 text-light-on-primary border border-light-outline-variant pixel-shadow px-5 py-2.5 font-label text-label-lg transition-colors cursor-pointer"
              >
                <LogIn className="w-4 h-4" />
                <span>{submitting ? t.auth.signingInBtn : t.auth.signInBtn}</span>
              </button>
            </form>
          )}
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="max-w-5xl w-full mx-auto text-center">
        <p className="font-body text-body-sm text-light-on-surface-variant">
          {t.header.brandName} · Plan-First Multi-Role Platform
        </p>
      </footer>
    </div>
  );
};
