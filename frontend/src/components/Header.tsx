import React, { useEffect, useState } from 'react';
import {
  Plus,
  FolderGit2,
  Languages,
  LogOut,
  OctagonAlert,
  ShieldCheck,
  Menu,
  Sun,
  BarChart3,
  Radio,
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
    <header className="sticky top-0 z-20 bg-light-surface-container-lowest border-b-2 border-light-outline-variant px-6 py-3 flex flex-wrap items-center justify-between gap-3">
      {/* Left: Mobile Menu Toggle, Active Repo & Backend Status */}
      <div className="flex items-center gap-2.5 flex-wrap">
        {onMenuClick && (
          <button
            type="button"
            onClick={onMenuClick}
            className="lg:hidden p-1.5 bg-light-surface-container-low border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container transition-colors cursor-pointer"
            title={t.sidebar.openMenuTooltip}
            aria-label={t.sidebar.openMenuTooltip}
          >
            <Menu className="w-4 h-4" />
          </button>
        )}

        <div className="hidden sm:flex items-center gap-1.5 px-3 py-1 bg-light-surface-container-low border border-light-outline-variant text-xs font-code text-light-on-surface">
          <FolderGit2 className="w-3.5 h-3.5 text-light-on-surface-variant" />
          <span className="font-bold">{t.header.repoLabel}</span>
          <span>{activeRepo}</span>
        </div>

        {/* Backend Online Status Pill */}
        <div
          className={`hidden md:flex items-center gap-1.5 px-2.5 py-1 border border-light-outline-variant font-label text-[11px] ${
            isBackendConnected
              ? 'bg-success-container text-on-success-container'
              : 'bg-light-error-container text-light-on-error-container'
          }`}
        >
          <span
            className={`w-2 h-2 ${
              isBackendConnected ? 'bg-success anim-pixel-blink' : 'bg-light-error'
            }`}
          />
          <span>{isBackendConnected ? t.common.fastApiOnline : t.common.fastApiOffline}</span>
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
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 border border-light-outline-variant font-label text-[11px] transition-colors cursor-pointer disabled:cursor-not-allowed ${
              safety.kill_switch_engaged
                ? 'bg-light-error text-light-on-error pixel-shadow'
                : safety.budget_tripped
                  ? 'bg-warning-container text-on-warning-container'
                  : safety.autonomous_mode
                    ? 'bg-success-container text-on-success-container hover:bg-light-error-container hover:text-light-on-error-container'
                    : 'bg-light-surface-container text-light-on-surface hover:bg-light-error-container hover:text-light-on-error-container'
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
            <span className="inline-flex items-center gap-1 px-2 py-1 border border-light-outline-variant bg-light-secondary-container text-light-on-secondary-container text-[11px] font-label">
              <span className="w-1.5 h-1.5 bg-light-primary anim-pixel-blink" />
              {t.safety.autoMergeActiveLabel}
            </span>
          )}
      </div>

      {/* Right: Morning Digest, KPI, Sentry, Language Switcher, New Task & Auth */}
      <div className="flex items-center gap-2 flex-wrap">
        {onMorningDigestClick && (
          <button
            type="button"
            onClick={onMorningDigestClick}
            className="inline-flex items-center gap-1.5 bg-light-surface-container-low hover:bg-light-secondary-container text-light-on-surface border border-light-outline-variant px-3 py-1.5 font-label text-[11px] transition-colors cursor-pointer"
            title={t.header.morningDigestTooltip}
          >
            <Sun className="w-3.5 h-3.5 text-light-tertiary" />
            <span>{t.header.morningDigestBtn}</span>
          </button>
        )}

        {onKPIClick && (
          <button
            type="button"
            onClick={onKPIClick}
            className="inline-flex items-center gap-1.5 bg-light-surface-container-low hover:bg-light-surface-container text-light-on-surface border border-light-outline-variant px-3 py-1.5 font-label text-[11px] transition-colors cursor-pointer"
            title={t.kpi.title}
          >
            <BarChart3 className="w-3.5 h-3.5 text-light-primary" />
            <span>{t.kpi.buttonLabel}</span>
          </button>
        )}

        {onSentryClick && (
          <button
            type="button"
            onClick={onSentryClick}
            className="inline-flex items-center gap-1.5 bg-light-error-container hover:bg-light-error hover:text-light-on-error text-light-on-error-container border border-light-outline-variant px-3 py-1.5 font-label text-[11px] transition-colors cursor-pointer"
            title={t.header.sentryWebhookTooltip}
          >
            <Radio className="w-3.5 h-3.5" />
            <span>{t.header.sentryWebhookBtn}</span>
          </button>
        )}

        {/* Language Switcher */}
        <div className="flex items-center bg-light-surface-container-low p-0.5 border border-light-outline-variant font-label text-[11px]">
          <Languages className="w-3.5 h-3.5 text-light-on-surface-variant ml-1.5 mr-1" />
          <button
            type="button"
            onClick={() => setLanguage('id')}
            className={`px-2 py-1 transition-colors cursor-pointer ${
              language === 'id'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
            title="Bahasa Indonesia"
          >
            ID
          </button>
          <button
            type="button"
            onClick={() => setLanguage('en')}
            className={`px-2 py-1 transition-colors cursor-pointer ${
              language === 'en'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
            title="English"
          >
            EN
          </button>
        </div>

        <button
          type="button"
          onClick={onNewTaskClick}
          className="inline-flex items-center gap-1.5 bg-light-primary hover:bg-light-primary-container text-light-on-primary border border-light-outline-variant pixel-shadow px-3.5 py-1.5 font-label text-[11px] transition-colors cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>{t.header.newTaskButton}</span>
          <kbd className="hidden sm:inline-block bg-light-primary-container border border-light-on-primary/30 text-light-on-primary px-1.5 py-0.5 text-[10px] font-code">
            {t.header.ctrlShortcut}
          </kbd>
        </button>

        {(principal || config?.login_required) && (
          <div className="flex items-center gap-2">
            {principal && (
              <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 bg-light-surface-container border border-light-outline-variant text-xs font-code text-light-on-surface">
                <ShieldCheck className="w-3.5 h-3.5 text-light-primary shrink-0" />
                <span className="max-w-[140px] truncate" title={principal.subject}>
                  {principal.kind === 'owner' ? principal.subject : t.auth.apiKeyBadge}
                </span>
              </div>
            )}
            <button
              type="button"
              onClick={() => void signOut()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-light-error-container hover:bg-light-error text-light-on-error-container hover:text-light-on-error border border-light-outline-variant font-label text-[11px] transition-colors cursor-pointer"
              title={t.auth.signOut}
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>{t.auth.signOut}</span>
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
