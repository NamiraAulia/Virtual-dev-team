import React, { useState, useEffect } from 'react';
import {
  X,
  Plus,
  Play,
  GitFork,
  AlertCircle,
  ShieldCheck,
  Wrench,
} from 'lucide-react';
import type { TaskCreateInput, Project, ExecutionMode, AnalysisType } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface TaskModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (data: TaskCreateInput, autoRun: boolean) => void;
  isLoading: boolean;
  defaultRepo?: string;
  projects?: Project[];
}

const FALLBACK_REPOSITORIES = [
  { id: 'NamiraAulia/gopos-app', label: 'gopos-app', desc: 'GoPOS Kasir POS' },
  { id: 'NamiraAulia/Virtual-dev-team', label: 'Virtual-dev-team', desc: 'Virtual Dev Team' },
];

export const TaskModal: React.FC<TaskModalProps> = ({
  isOpen,
  onClose,
  onSubmit,
  isLoading,
  defaultRepo = 'NamiraAulia/gopos-app',
  projects = [],
}) => {
  const { t } = useLanguage();
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [businessContext, setBusinessContext] = useState('');
  const [executionMode, setExecutionMode] = useState<ExecutionMode>('analysis_only');
  const [analysisType, setAnalysisType] = useState<AnalysisType>('feature_analysis');
  const [repo, setRepo] = useState(defaultRepo);
  const [autoRun, setAutoRun] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [prevSync, setPrevSync] = useState({ isOpen, defaultRepo });

  if (prevSync.isOpen !== isOpen || prevSync.defaultRepo !== defaultRepo) {
    setPrevSync({ isOpen, defaultRepo });
    if (isOpen) {
      setRepo(defaultRepo);
    }
  }

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const quickRepositories =
    projects.length > 0
      ? Array.from(
          new Map(
            projects.map((p) => [
              p.repo_full_name.toLowerCase(),
              {
                id: p.repo_full_name,
                label: p.name || p.repo_full_name.split('/').pop() || p.repo_full_name,
                desc: p.repo_full_name,
              },
            ])
          ).values()
        )
      : FALLBACK_REPOSITORIES;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError(t.taskModal.errTitleRequired);
      return;
    }
    if (!description.trim()) {
      setError(t.taskModal.errDescRequired);
      return;
    }

    // Clean and normalize repo (e.g., handles pasting full https://github.com/owner/repo)
    let cleanRepo = repo.trim();
    cleanRepo = cleanRepo.replace(/^https?:\/\/github\.com\//i, '').replace(/\.git$/i, '').trim();

    if (!cleanRepo || !cleanRepo.includes('/')) {
      setError(t.taskModal.errRepoRequired);
      return;
    }

    setError(null);
    onSubmit(
      {
        title: title.trim(),
        description: description.trim(),
        repo_full_name: cleanRepo,
        execution_mode: executionMode,
        analysis_type: analysisType,
        business_context: businessContext.trim() || undefined,
      },
      autoRun
    );
    setTitle('');
    setDescription('');
    setBusinessContext('');
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-light-inverse-surface/40 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="bg-light-surface-container-lowest border border-light-outline-variant rounded-2xl w-full max-w-xl pixel-pixel-shadow-lg overflow-hidden animate-in fade-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="flex items-center justify-between p-5 border-b border-light-outline-variant/40 bg-light-surface-container-low/50">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-light-secondary-container border border-light-outline-variant flex items-center justify-center text-light-primary">
              <Plus className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-light-on-surface">
                {t.taskModal.modalTitle}
              </h2>
              <p className="text-xs text-light-on-surface-variant font-body">
                {t.taskModal.modalSubtitle}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-light-on-surface-variant hover:text-light-on-surface p-1.5 rounded-lg hover:bg-light-surface-container transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Modal Form Body */}
        <form onSubmit={handleSubmit} className="p-5 space-y-4 max-h-[82vh] overflow-y-auto">
          {error && (
            <div className="p-3 bg-light-error-container border border-light-error rounded-xl flex items-center gap-2 text-light-on-error-container text-xs font-code">
              <AlertCircle className="w-4 h-4 text-light-error shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Execution Mode Selector */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface">
              {t.taskModal.executionModeLabel}
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setExecutionMode('analysis_only')}
                className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                  executionMode === 'analysis_only'
                    ? 'bg-success-container border-emerald-400 ring-1 ring-emerald-400/30'
                    : 'bg-light-surface-container-lowest border-light-outline-variant hover:bg-light-surface-container-low'
                }`}
              >
                <div className="flex items-center gap-1.5 text-xs font-bold text-light-on-surface">
                  <ShieldCheck className="w-3.5 h-3.5 text-success shrink-0" />
                  <span>{t.taskModal.modeAnalysisOnlyTitle}</span>
                </div>
                <p className="text-[11px] text-light-on-surface-variant mt-0.5 leading-snug">
                  {t.taskModal.modeAnalysisOnlyDesc}
                </p>
              </button>

              <button
                type="button"
                onClick={() => setExecutionMode('plan_then_patch')}
                className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                  executionMode === 'plan_then_patch'
                    ? 'bg-light-secondary-container border-indigo-400 ring-1 ring-indigo-400/30'
                    : 'bg-light-surface-container-lowest border-light-outline-variant hover:bg-light-surface-container-low'
                }`}
              >
                <div className="flex items-center gap-1.5 text-xs font-bold text-light-on-surface">
                  <Wrench className="w-3.5 h-3.5 text-light-primary shrink-0" />
                  <span>{t.taskModal.modePlanPatchTitle}</span>
                </div>
                <p className="text-[11px] text-light-on-surface-variant mt-0.5 leading-snug">
                  {t.taskModal.modePlanPatchDesc}
                </p>
              </button>
            </div>
          </div>

          {/* Analysis Focus Pills */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface">
              {t.taskModal.analysisTypeLabel}
            </label>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { id: 'feature_analysis', label: t.taskModal.typeFeatureAnalysis },
                  { id: 'gap_analysis', label: t.taskModal.typeGapAnalysis },
                  { id: 'codebase_onboarding', label: t.taskModal.typeOnboarding },
                  { id: 'bug_rca', label: t.taskModal.typeBugRca },
                ] as const
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setAnalysisType(item.id)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all border cursor-pointer ${
                    analysisType === item.id
                      ? 'bg-light-primary border-indigo-600 text-white shadow-2xs'
                      : 'bg-light-surface-container-lowest border-light-outline-variant text-light-on-surface-variant hover:bg-light-surface-container-low'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          {/* Repo Input with Quick Selectors */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface flex items-center justify-between">
              <span className="flex items-center gap-1.5">
                <GitFork className="w-3.5 h-3.5 text-light-on-surface-variant" />
                {t.taskModal.repoLabel}
              </span>
              <span className="text-[10px] font-normal text-light-on-surface-variant font-code">
                {t.taskModal.repoHint}
              </span>
            </label>

            {/* Quick Repository Selector Pills */}
            <div className="flex flex-wrap gap-1.5 pb-1">
              {quickRepositories.map((r) => {
                const isSelected =
                  repo.toLowerCase() === r.id.toLowerCase() ||
                  repo.toLowerCase().includes(r.id.toLowerCase());
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setRepo(r.id)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-code transition-all border text-left cursor-pointer ${
                      isSelected
                        ? 'bg-light-secondary-container border-indigo-400 text-light-primary font-semibold ring-1 ring-indigo-400/30'
                        : 'bg-light-surface-container-lowest border-light-outline-variant text-light-on-surface-variant hover:bg-light-surface-container-low hover:border-light-outline-variant'
                    }`}
                    title={r.desc}
                  >
                    <span>{r.label}</span>
                  </button>
                );
              })}
            </div>

            <input
              type="text"
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
              placeholder={t.taskModal.repoPlaceholder}
              className="w-full text-xs font-code px-3.5 py-2.5 bg-light-surface-container-low border border-light-outline-variant rounded-xl text-light-on-surface focus:bg-light-surface-container-lowest focus:outline-none focus:ring-2 focus:ring-light-primary/20 focus:border-light-primary"
            />
          </div>

          {/* Task Title Input */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface">
              {t.taskModal.titleLabel}
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t.taskModal.titlePlaceholder}
              className="w-full text-xs px-3.5 py-2.5 bg-light-surface-container-low border border-light-outline-variant rounded-xl text-light-on-surface focus:bg-light-surface-container-lowest focus:outline-none focus:ring-2 focus:ring-light-primary/20 focus:border-light-primary"
            />
          </div>

          {/* Description / Stacktrace */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface flex items-center justify-between">
              <span>{t.taskModal.descLabel}</span>
              <span className="text-[10px] font-normal text-light-on-surface-variant">
                {t.taskModal.descHint}
              </span>
            </label>
            <textarea
              rows={4}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t.taskModal.descPlaceholder}
              className="w-full text-xs font-code px-3.5 py-2.5 bg-light-surface-container-low border border-light-outline-variant rounded-xl text-light-on-surface focus:bg-light-surface-container-lowest focus:outline-none focus:ring-2 focus:ring-light-primary/20 focus:border-light-primary resize-none"
            />
          </div>

          {/* Optional Business Context / Stakeholder Request */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-light-on-surface flex items-center justify-between">
              <span>{t.taskModal.businessContextLabel}</span>
              <span className="text-[10px] font-normal text-light-on-surface-variant">
                {t.taskModal.businessContextHint}
              </span>
            </label>
            <textarea
              rows={2}
              value={businessContext}
              onChange={(e) => setBusinessContext(e.target.value)}
              placeholder={t.taskModal.businessContextPlaceholder}
              className="w-full text-xs px-3.5 py-2 bg-light-surface-container-low border border-light-outline-variant rounded-xl text-light-on-surface focus:bg-light-surface-container-lowest focus:outline-none focus:ring-2 focus:ring-light-primary/20 focus:border-light-primary resize-none"
            />
          </div>

          {/* Auto-Run Toggle */}
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-xl flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Play className="w-4 h-4 text-light-primary" />
              <div>
                <div className="text-xs font-bold text-light-on-surface">
                  {t.taskModal.autoRunTitle}
                </div>
                <div className="text-[11px] text-light-on-surface-variant">
                  {t.taskModal.autoRunSubtitle}
                </div>
              </div>
            </div>
            <input
              type="checkbox"
              checked={autoRun}
              onChange={(e) => setAutoRun(e.target.checked)}
              className="w-4 h-4 text-light-primary rounded border-light-outline-variant focus:ring-light-primary cursor-pointer"
            />
          </div>

          {/* Action Buttons */}
          <div className="pt-2 flex items-center justify-end gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-semibold text-light-on-surface-variant hover:bg-light-surface-container rounded-xl transition-colors cursor-pointer"
            >
              {t.common.cancel}
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="px-4 py-2 bg-light-primary hover:bg-light-primary-container active:bg-indigo-800 text-white text-xs font-bold rounded-xl pixel-shadow transition-all cursor-pointer disabled:opacity-50"
            >
              {isLoading ? t.taskModal.creatingTaskBtn : t.taskModal.createTaskBtn}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
