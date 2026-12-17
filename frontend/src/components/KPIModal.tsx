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
      className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-3xl max-h-[88vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-100 text-indigo-700 flex items-center justify-center">
              <BarChart3 className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900">{t.kpi.title}</h2>
              <p className="text-xs text-slate-500">{t.kpi.subtitle}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={loadSummary}
              className="p-1.5 rounded-lg text-slate-500 hover:text-indigo-600 hover:bg-indigo-50 transition-colors cursor-pointer"
              title={t.kpi.refreshTooltip}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 transition-colors cursor-pointer"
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
                <div className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/60">
                  <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
                    <span>{t.kpi.acceptanceRate}</span>
                    {metrics.acceptance_target_met ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-amber-500" />
                    )}
                  </div>
                  <div className="text-2xl font-bold text-slate-900 font-mono">
                    {metrics.acceptance_rate_pct}%
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px]">
                    <span className="text-slate-500">{t.kpi.acceptanceTarget}</span>
                    <span
                      className={`font-semibold ${
                        metrics.acceptance_target_met ? 'text-emerald-700' : 'text-amber-700'
                      }`}
                    >
                      {metrics.accepted_tasks}/{metrics.decided_tasks}
                    </span>
                  </div>
                </div>

                {/* Avg Turnaround */}
                <div className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/60">
                  <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
                    <span>{t.kpi.turnaroundTime}</span>
                    <Clock className="w-4 h-4 text-indigo-600" />
                  </div>
                  <div className="text-2xl font-bold text-slate-900 font-mono">
                    {metrics.avg_turnaround_minutes} {t.kpi.minutesUnit}
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px]">
                    <span className="text-slate-500">{t.kpi.turnaroundTarget}</span>
                    <span
                      className={`font-semibold ${
                        metrics.turnaround_target_met ? 'text-emerald-700' : 'text-amber-700'
                      }`}
                    >
                      {metrics.turnaround_target_met ? t.kpi.targetMet : t.kpi.targetMissed}
                    </span>
                  </div>
                </div>

                {/* Token & Cost */}
                <div className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/60">
                  <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
                    <span>{t.kpi.tokenCost}</span>
                    <Coins className="w-4 h-4 text-amber-600" />
                  </div>
                  <div className="text-2xl font-bold text-slate-900 font-mono">
                    ${metrics.estimated_cost_usd.toFixed(4)}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 font-mono">
                    {metrics.total_tokens.toLocaleString()} tokens
                  </div>
                </div>

                {/* CI Self-Healing */}
                <div className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/60">
                  <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
                    <span>{t.kpi.ciSelfHeal}</span>
                    <Wrench className="w-4 h-4 text-violet-600" />
                  </div>
                  <div className="text-2xl font-bold text-slate-900 font-mono">
                    {metrics.ci_self_heal_events + metrics.pr_review_events}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {t.kpi.ciEventsLabel}: {metrics.ci_self_heal_events} • {t.kpi.prEventsLabel}:{' '}
                    {metrics.pr_review_events}
                  </div>
                </div>
              </div>

              {/* Autonomous Level 5 Watchdog Telemetry */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 px-3.5 py-2.5 rounded-xl border border-indigo-200/80 bg-indigo-50/40 text-xs">
                <div>
                  <div className="text-[11px] text-slate-500">{t.kpi.autoMergedLabel}</div>
                  <div className="font-mono font-bold text-slate-900 text-base">
                    {metrics.auto_merged_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-slate-500">{t.kpi.healedVerifiedLabel}</div>
                  <div className="font-mono font-bold text-emerald-700 text-base">
                    {metrics.healed_verified_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-slate-500">{t.kpi.autoRolledBackLabel}</div>
                  <div className="font-mono font-bold text-rose-700 text-base">
                    {metrics.auto_rolled_back_count ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-slate-500">{t.kpi.autoSuccessRateLabel}</div>
                  <div className="font-mono font-bold text-indigo-700 text-base">
                    {(metrics.autonomous_success_rate_pct ?? 100).toFixed(1)}%
                  </div>
                </div>
              </div>

              {/* Episodic Memory Section */}
              <div className="border border-slate-200 rounded-xl p-4 bg-white">
                <div className="flex items-center gap-2 mb-3">
                  <Brain className="w-4 h-4 text-indigo-600" />
                  <h3 className="text-sm font-bold text-slate-900">{t.kpi.memoriesTitle}</h3>
                  <span className="ml-auto text-xs font-mono bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded-full border border-indigo-200">
                    {data.episodic_memories.length}
                  </span>
                </div>

                <form onSubmit={handleAddMemory} className="flex gap-2 mb-4">
                  <input
                    type="text"
                    value={newLesson}
                    onChange={(e) => setNewLesson(e.target.value)}
                    placeholder={t.kpi.addMemoryPlaceholder}
                    className="flex-1 text-xs px-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  <button
                    type="submit"
                    disabled={saving || !newLesson.trim()}
                    className="flex items-center gap-1 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>{t.kpi.addMemoryBtn}</span>
                  </button>
                </form>

                {data.episodic_memories.length === 0 ? (
                  <p className="text-xs text-slate-500 italic py-3 text-center">
                    {t.kpi.memoriesEmpty}
                  </p>
                ) : (
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {data.episodic_memories.map((mem) => (
                      <div
                        key={mem.id}
                        className="flex items-start justify-between gap-3 p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs"
                      >
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span
                              className={`px-1.5 py-0.5 rounded font-mono text-[10px] font-semibold ${
                                mem.source === 'auto_rollback'
                                  ? 'bg-rose-100 text-rose-800'
                                  : mem.source === 'prod_verified'
                                    ? 'bg-emerald-100 text-emerald-800'
                                    : mem.source === 'ci_failure'
                                      ? 'bg-amber-100 text-amber-800'
                                      : 'bg-indigo-100 text-indigo-800'
                              }`}
                            >
                              {mem.source}
                            </span>
                            <span className="text-[11px] font-mono text-slate-500">
                              {mem.repo_full_name}
                            </span>
                          </div>
                          <p className="text-slate-800">{mem.lesson}</p>
                        </div>
                        <button
                          onClick={() => handleDeleteMemory(mem.id)}
                          className="p-1 text-slate-400 hover:text-rose-600 rounded cursor-pointer"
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
            <div className="py-10 text-center text-xs text-rose-600">{t.kpi.loadError}</div>
          ) : (
            <div className="py-10 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
              <RefreshCw className="w-5 h-5 animate-spin text-indigo-500" />
              <span>{t.kpi.loadingTelemetry}</span>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-200 bg-slate-50 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-xs font-semibold cursor-pointer"
          >
            {t.kpi.close}
          </button>
        </div>
      </div>
    </div>
  );
};
