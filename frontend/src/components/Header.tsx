import React, { useEffect, useState } from 'react';
import {
  Plus,
  FolderGit2,
  Languages,
  LogOut,
  OctagonAlert,
  ShieldCheck,
  Menu,
} from 'lucide-react';
import { api, type SafetyStatusResponse } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';

interface HeaderProps {
  onNewTaskClick: () => void;
  onSentryClick?: () => void;
  onMorningDigestClick?: () => void;
  onKPIClick?: () => void;
  onMenuClick?: () => void;
  isBackendConnected: boolean;
  activeRepo?: string;
}

export const Header: React.FC<HeaderProps> = ({
  onNewTaskClick,
  onSentryClick,
  onMorningDigestClick,
  onKPIClick,
  onMenuClick,
  isBackendConnected,
  activeRepo = 'gopos-app',
}) => {
  const { language, setLanguage, t } = useLanguage();
  const { config, principal, signOut } = useAuth();
  const [safety, setSafety] = useState<SafetyStatusResponse | null>(null);
  const [togglingSafety, setTogglingSafety] = useState(false);

  useEffect(() => {
    if (!isBackendConnected) return;
    let active = true;
    api
      .getSafetyStatus()
      .then((res) => {
        if (active) setSafety(res);
      })
      .catch(() => {
        // Ignore when backend or auth not ready
      });
    return () => {
      active = false;
    };
  }, [isBackendConnected, principal]);

  const handleToggleKillSwitch = async () => {
    if (!safety || safety.env_kill_switch || togglingSafety) return;
    const willEngage = !safety.runtime_kill_switch;
    const confirmMsg = willEngage ? t.safety.confirmEngage : t.safety.confirmRelease;
    if (!window.confirm(confirmMsg)) return;

    setTogglingSafety(true);
    try {
      const next = await api.toggleKillSwitch(
        willEngage,
        willEngage ? 'Manual emergency stop from Header UI' : undefined,
      );
      setSafety(next);
    } catch {
      // Ignore transient errors
    } finally {
      setTogglingSafety(false);
    }
  };

  return (
    <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between sticky top-0 z-20 shadow-xs">
      {/* Left: Mobile Menu Toggle, Active Repo & Backend Status */}
      <div className="flex items-center gap-3 flex-wrap">
        {onMenuClick && (
          <button
            type="button"
            onClick={onMenuClick}
            className="lg:hidden p-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition-colors cursor-pointer"
            title={t.sidebar.openMenuTooltip}
            aria-label={t.sidebar.openMenuTooltip}
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="hidden sm:flex items-center gap-1.5 px-3 py-1 rounded-lg bg-slate-50 border border-slate-200 text-xs font-mono text-slate-700">
          <FolderGit2 className="w-3.5 h-3.5 text-slate-500" />
          <span className="font-semibold text-slate-900">{t.header.repoLabel}</span>
          <span>{activeRepo}</span>
        </div>

        {/* Backend Online Status Pill */}
        <div
          className={`hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-mono ${
            isBackendConnected
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              isBackendConnected ? 'bg-emerald-500' : 'bg-rose-500'
            }`}
          />
          <span className="font-semibold">
            {isBackendConnected ? t.common.fastApiOnline : t.common.fastApiOffline}
          </span>
        </div>

        {safety && (
          <button
            type="button"
            disabled={safety.env_kill_switch || togglingSafety}
            onClick={() => void handleToggleKillSwitch()}
            title={
              safety.env_kill_switch
                ? t.safety.envLockedHint
                : safety.kill_switch_engaged
                  ? t.safety.clickToRelease
                  : `${t.safety.clickToEngage} ($${safety.daily_cost_usd.toFixed(4)} / $${safety.daily_budget_usd.toFixed(2)})`
            }
            className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-mono font-bold transition-all cursor-pointer disabled:cursor-not-allowed ${
              safety.kill_switch_engaged
                ? 'bg-rose-600 text-white border-rose-700 shadow-xs'
                : safety.budget_tripped
                  ? 'bg-amber-100 text-amber-900 border-amber-300'
                  : safety.autonomous_mode
                    ? 'bg-emerald-50 hover:bg-rose-50 text-emerald-800 hover:text-rose-700 border-emerald-300'
                    : 'bg-slate-100 hover:bg-rose-50 text-slate-700 hover:text-rose-700 border-slate-200'
            }`}
          >
            <OctagonAlert className="w-3.5 h-3.5" />
            <span>
              {safety.kill_switch_engaged
                ? t.safety.haltedLabel
                : safety.budget_tripped
                  ? t.safety.budgetTrippedLabel
                  : safety.autonomous_mode
                    ? t.safety.autoActiveLabel
                    : t.safety.guardedLabel}
            </span>
          </button>
        )}

        {safety &&
          safety.autonomous_mode &&
          safety.autonomous_auto_merge &&
          !safety.kill_switch_engaged &&
          !safety.budget_tripped && (
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-indigo-200 bg-indigo-50 text-indigo-800 text-[11px] font-mono font-bold">
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 animate-pulse" />
              {t.safety.autoMergeActiveLabel}
            </span>
          )}
      </div>

      {/* Right: Sentry Webhook, Morning Digest, Language Switcher, & New Task Button */}
      <div className="flex items-center gap-2.5 flex-wrap">
        {onMorningDigestClick && (
          <button
            onClick={onMorningDigestClick}
            className="flex items-center gap-1.5 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 px-3 py-1.5 rounded-lg text-xs font-medium transition-all shadow-xs cursor-pointer"
            title={t.header.morningDigestTooltip}
          >
            <span>🌅 {t.header.morningDigestBtn}</span>
          </button>
        )}

        {onKPIClick && (
          <button
            onClick={onKPIClick}
            className="flex items-center gap-1.5 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 px-3 py-1.5 rounded-lg text-xs font-medium transition-all shadow-xs cursor-pointer"
            title={t.kpi.title}
          >
            <span>📊 {t.kpi.buttonLabel}</span>
          </button>
        )}

        {onSentryClick && (
          <button
            onClick={onSentryClick}
            className="flex items-center gap-1.5 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 px-3 py-1.5 rounded-lg text-xs font-medium transition-all shadow-xs cursor-pointer"
            title={t.header.sentryWebhookTooltip}
          >
            <span className="w-1.5 h-1.5 rounded-full bg-rose-600" />
            <span>{t.header.sentryWebhookBtn}</span>
          </button>
        )}

        {/* Language Switcher Pill */}
        <div className="flex items-center bg-slate-100 p-1 rounded-lg border border-slate-200 text-xs font-mono">
          <Languages className="w-3.5 h-3.5 text-slate-500 ml-1 mr-1.5" />
          <button
            onClick={() => setLanguage('id')}
            className={`px-2 py-0.5 rounded text-[11px] font-bold transition-all cursor-pointer ${
              language === 'id'
                ? 'bg-white text-indigo-700 shadow-xs border border-slate-200/80'
                : 'text-slate-500 hover:text-slate-900'
            }`}
            title="Bahasa Indonesia"
          >
            ID
          </button>
          <button
            onClick={() => setLanguage('en')}
            className={`px-2 py-0.5 rounded text-[11px] font-bold transition-all cursor-pointer ${
              language === 'en'
                ? 'bg-white text-indigo-700 shadow-xs border border-slate-200/80'
                : 'text-slate-500 hover:text-slate-900'
            }`}
            title="English"
          >
            EN
          </button>
        </div>

        <button
          onClick={onNewTaskClick}
          className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 active:bg-indigo-800 text-white px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all shadow-xs hover:shadow-indigo-200/50 cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>{t.header.newTaskButton}</span>
          <kbd className="hidden sm:inline-block bg-indigo-700/60 border border-indigo-400/30 text-indigo-100 px-1.5 py-0.2 rounded text-[10px] font-mono font-normal">
            {t.header.ctrlShortcut}
          </kbd>
        </button>

        {config?.login_required && principal && (
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 border border-slate-200 text-xs font-mono text-slate-700">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            <span className="max-w-[140px] truncate" title={principal.subject}>
              {principal.kind === 'owner' ? principal.subject : t.auth.apiKeyBadge}
            </span>
            <button
              type="button"
              onClick={() => void signOut()}
              className="ml-1 text-slate-500 hover:text-rose-600 transition-colors cursor-pointer"
              title={t.auth.signOut}
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
