import React, { useEffect, useState } from 'react';
import {
  X,
  BarChart3,
  CheckCircle2,
  AlertTriangle,
  Clock,
  Coins,
  Wrench,
  Brain,
  Trash2,
  Plus,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api/client';
import { useLanguage } from '../context/LanguageContext';
import type { KPISummaryResponse } from '../types';

interface KPIModalProps {
  isOpen: boolean;
  onClose: () => void;
  activeRepo?: string;
}

export const KPIModal: React.FC<KPIModalProps> = ({ isOpen, onClose, activeRepo }) => {
  const { t } = useLanguage();
  const [data, setData] = useState<KPISummaryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [newLesson, setNewLesson] = useState('');
  const [saving, setSaving] = useState(false);
  const [prevIsOpen, setPrevIsOpen] = useState(false);

  if (isOpen !== prevIsOpen) {
    setPrevIsOpen(isOpen);
    if (isOpen) {
      setLoading(true);
      setLoadError(false);
    }
  }

  const loadSummary = async () => {
    setLoading(true);
    setLoadError(false);
    try {
      const res = await api.getKPISummary();
      setData(res);
    } catch (err) {
      console.error('Failed to load KPI summary', err);
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    api
      .getKPISummary()
      .then((res) => {
        if (active) {
          setData(res);
          setLoadError(false);
        }
      })
      .catch((err) => {
        console.error('Failed to load KPI summary', err);
        if (active) setLoadError(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [isOpen]);

  if (!isOpen) return null;

  const handleAddMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newLesson.trim() || saving) return;
    setSaving(true);
    try {
      await api.createEpisodicMemory({
        repo_full_name: activeRepo || '*',
        source: 'manual',
        lesson: newLesson.trim(),
        tags: ['owner_preference'],
      });
      setNewLesson('');
      await loadSummary();
    } catch (err) {
      console.error('Failed to add episodic memory', err);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteMemory = async (id: string) => {
    try {
      await api.deleteEpisodicMemory(id);
      await loadSummary();
    } catch (err) {
      console.error('Failed to delete episodic memory', err);
    }
  };

  const metrics = data?.metrics;

  return (
    <div
      className="fixed inset-0 z-50 bg-light-scrim/50 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-light-surface-container-lowest rounded-2xl border border-light-outline-variant shadow-2xl w-full max-w-3xl max-h-[88vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-light-secondary-container text-light-primary flex items-center justify-center">
              <BarChart3 className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-light-on-surface">{t.kpi.title}</h2>
              <p className="text-xs text-light-on-surface-variant">{t.kpi.subtitle}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={loadSummary}
              className="p-1.5 rounded-lg text-light-on-surface-variant hover:text-light-primary hover:bg-light-secondary-container transition-colors cursor-pointer"
              title={t.kpi.refreshTooltip}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container-high/60 transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto space-y-6">
          {metrics ? (
            <>
              {/* Top 4 KPI Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {/* Acceptance Rate */}
                <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low/60">
                  <div className="flex items-center justify-between text-xs text-light-on-surface-variant mb-1">
                    <span>{t.kpi.acceptanceRate}</span>
                    {metrics.acceptance_target_met ? (
                      <CheckCircle2 className="w-4 h-4 text-success" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-amber-500" />
                    )}
                  </div>
                  <div className="text-2xl font-bold text-light-on-surface font-code">
                    {metrics.acceptance_rate_pct}%
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px]">
                    <span className="text-light-on-surface-variant">{t.kpi.acceptanceTarget}</span>
                    <span
                      className={`font-semibold ${
                        metrics.acceptance_target_met ? 'text-on-success-container' : 'text-warning'
                      }`}
                    >
                      {metrics.accepted_tasks}/{metrics.decided_tasks}
                    </span>
                  </div>
                </div>

                {/* Avg Turnaround */}
                <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low/60">
                  <div className="flex items-center justify-between text-xs text-light-on-surface-variant mb-1">
                    <span>{t.kpi.turnaroundTime}</span>
                    <Clock className="w-4 h-4 text-light-primary" />
                  </div>
                  <div className="text-2xl font-bold text-light-on-surface font-code">
                    {metrics.avg_turnaround_minutes} {t.kpi.minutesUnit}
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px]">
                    <span className="text-light-on-surface-variant">{t.kpi.turnaroundTarget}</span>
                    <span
                      className={`font-semibold ${
                        metrics.turnaround_target_met ? 'text-on-success-container' : 'text-warning'
                      }`}
                    >
                      {metrics.turnaround_target_met ? t.kpi.targetMet : t.kpi.targetMissed}
                    </span>
                  </div>
                </div>

                {/* Token & Cost */}
                <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low/60">
                  <div className="flex items-center justify-between text-xs text-light-on-surface-variant mb-1">
                    <span>{t.kpi.tokenCost}</span>
                    <Coins className="w-4 h-4 text-warning" />
                  </div>
                  <div className="text-2xl font-bold text-light-on-surface font-code">
                    ${metrics.estimated_cost_usd.toFixed(4)}
                  </div>
                  <div className="mt-1 text-[11px] text-light-on-surface-variant font-code">
                    {metrics.total_tokens.toLocaleString()} tokens
                  </div>
                </div>

                {/* CI Self-Healing */}
                <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low/60">
                  <div className="flex items-center justify-between text-xs text-light-on-surface-variant mb-1">
                    <span>{t.kpi.ciSelfHeal}</span>
                    <Wrench className="w-4 h-4 text-violet-600" />
                  </div>
                  <div className="text-2xl font-bold text-light-on-surface font-code">
                    {metrics.ci_self_heal_events + metrics.pr_review_events}
                  </div>
                  <div className="mt-1 text-[11px] text-light-on-surface-variant">
                    {t.kpi.ciEventsLabel}: {metrics.ci_self_heal_events} • {t.kpi.prEventsLabel}:{' '}
                    {metrics.pr_review_events}
                  </div>
                </div>
              </div>

              {/* Autonomous Level 5 Watchdog Telemetry */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 px-3.5 py-2.5 rounded-xl border border-light-outline-variant/80 bg-light-secondary-container/40 text-xs">
                <div>
                  <div className="text-[11px] text-light-on-surface-variant">{t.kpi.autoMergedLabel}</div>
                  <div className="font-code font-bold text-light-on-surface text-base">
                    {metrics.auto_merged_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-light-on-surface-variant">{t.kpi.healedVerifiedLabel}</div>
                  <div className="font-code font-bold text-on-success-container text-base">
                    {metrics.healed_verified_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-light-on-surface-variant">{t.kpi.autoRolledBackLabel}</div>
                  <div className="font-code font-bold text-light-error text-base">
                    {metrics.auto_rolled_back_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-light-on-surface-variant">{t.kpi.autoSuccessRateLabel}</div>
                  <div className="font-code font-bold text-light-primary text-base">
                    {(metrics.autonomous_success_rate_pct ?? 100).toFixed(1)}%
                  </div>
                </div>
              </div>

              {/* Episodic Memory Section */}
              <div className="border border-light-outline-variant rounded-xl p-4 bg-light-surface-container-lowest">
                <div className="flex items-center gap-2 mb-3">
                  <Brain className="w-4 h-4 text-light-primary" />
                  <h3 className="text-sm font-bold text-light-on-surface">{t.kpi.memoriesTitle}</h3>
                  <span className="ml-auto text-xs font-code bg-light-secondary-container text-light-primary px-2 py-0.5 rounded-full border border-light-outline-variant">
                    {data.episodic_memories.length}
                  </span>
                </div>

                <form onSubmit={handleAddMemory} className="flex gap-2 mb-4">
                  <input
                    type="text"
                    value={newLesson}
                    onChange={(e) => setNewLesson(e.target.value)}
                    placeholder={t.kpi.addMemoryPlaceholder}
                    className="flex-1 text-xs px-3 py-2 rounded-lg border border-light-outline-variant focus:outline-none focus:ring-2 focus:ring-light-primary"
                  />
                  <button
                    type="submit"
                    disabled={saving || !newLesson.trim()}
                    className="flex items-center gap-1 px-3 py-2 rounded-lg bg-light-primary hover:bg-light-primary-container disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>{t.kpi.addMemoryBtn}</span>
                  </button>
                </form>

                {data.episodic_memories.length === 0 ? (
                  <p className="text-xs text-light-on-surface-variant italic py-3 text-center">
                    {t.kpi.memoriesEmpty}
                  </p>
                ) : (
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {data.episodic_memories.map((mem) => (
                      <div
                        key={mem.id}
                        className="flex items-start justify-between gap-3 p-2.5 rounded-lg bg-light-surface-container-low border border-light-outline-variant text-xs"
                      >
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span
                              className={`px-1.5 py-0.5 rounded font-code text-[10px] font-semibold ${
                                mem.source === 'auto_rollback'
                                  ? 'bg-light-error-container text-light-on-error-container'
                                  : mem.source === 'prod_verified'
                                    ? 'bg-success-container text-on-success-container'
                                    : mem.source === 'ci_failure'
                                      ? 'bg-warning-container text-on-warning-container'
                                      : 'bg-light-secondary-container text-light-on-secondary-container'
                              }`}
                            >
                              {mem.source}
                            </span>
                            <span className="text-[11px] font-code text-light-on-surface-variant">
                              {mem.repo_full_name}
                            </span>
                          </div>
                          <p className="text-light-on-surface">{mem.lesson}</p>
                        </div>
                        <button
                          onClick={() => handleDeleteMemory(mem.id)}
                          className="p-1 text-light-on-surface-variant hover:text-light-error rounded cursor-pointer"
                          title={t.kpi.deleteTooltip}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : loadError ? (
            <div className="py-10 text-center text-xs text-light-error">{t.kpi.loadError}</div>
          ) : (
            <div className="py-10 text-center text-xs text-light-on-surface-variant flex flex-col items-center gap-2">
              <RefreshCw className="w-5 h-5 animate-spin text-indigo-500" />
              <span>{t.kpi.loadingTelemetry}</span>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-light-outline-variant bg-light-surface-container-low flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-light-inverse-surface text-white text-xs font-semibold cursor-pointer"
          >
            {t.kpi.close}
          </button>
        </div>
      </div>
    </div>
  );
};
