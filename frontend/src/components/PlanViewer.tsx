import React, { useMemo, useState } from 'react';
import {
  Sparkles,
  CheckCircle2,
  FileCode2,
  Clock,
  Shield,
  Layers,
  HelpCircle,
  MessageSquare,
  XCircle,
  Check,
  Activity,
  Loader2,
  ArrowDown,
  Download,
  ShieldCheck,
  AlertTriangle,
} from 'lucide-react';
import type { StandardPlan, Task } from '../types';
import { api } from '../api/client';
import { useLanguage } from '../context/LanguageContext';
import { CriticalAnalysisPanels } from './CriticalAnalysisPanels';

interface PlanViewerProps {
  plan: StandardPlan | null | undefined;
  task: Task | undefined;
  isLoading: boolean;
  onGeneratePlan: () => void;
  onDecide: (
    decision: 'approve' | 'revise' | 'reject' | 'complete_analysis',
    selectedOption?: string,
    notes?: string
  ) => void;
  isDecideLoading: boolean;
  isGenerateLoading: boolean;
  onApproveProposed?: () => void;
  onRejectProposed?: () => void;
  isProposedActionLoading?: boolean;
}

export const PlanViewer: React.FC<PlanViewerProps> = ({
  plan,
  task,
  isLoading,
  onGeneratePlan,
  onDecide,
  isDecideLoading,
  isGenerateLoading,
  onApproveProposed,
  onRejectProposed,
  isProposedActionLoading = false,
}) => {
  const { t, format } = useLanguage();
  const [userSelection, setUserSelection] = useState<{ key: string; optionId: string } | null>(null);
  const [showRevisionModal, setShowRevisionModal] = useState(false);
  const [revisionNotes, setRevisionNotes] = useState('');
  const [isExporting, setIsExporting] = useState(false);

  const selectionKey = `${task?.id ?? ''}:${plan?.selected_option ?? ''}:${plan?.recommendation ?? ''}`;

  const defaultOptionId = useMemo(() => {
    if (!plan) return 'B';
    if (plan.selected_option) return plan.selected_option;
    const recommended = plan.options?.find((opt) => plan.recommendation?.includes(opt.id));
    if (recommended) return recommended.id;
    if (plan.options && plan.options.length > 0) return plan.options[0].id;
    return 'B';
  }, [plan]);

  const selectedOptionId =
    userSelection && userSelection.key === selectionKey ? userSelection.optionId : defaultOptionId;

  const setSelectedOptionId = (optionId: string) => {
    setUserSelection({ key: selectionKey, optionId });
  };

  const handleExportMarkdown = async () => {
    if (!task) return;
    setIsExporting(true);
    try {
      const exported = await api.exportPlan(task.id);
      const blob = new Blob([exported.markdown], { type: 'text/markdown;charset=utf-8' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = exported.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      // Non-blocking fallback
    } finally {
      setIsExporting(false);
    }
  };

  if (!task) return null;

  const scrollToActionControls = () => {
    const el = document.getElementById('action-controls-panel');
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  };

  if (isLoading || isGenerateLoading) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center space-y-3 shadow-xs">
        <div className="w-12 h-12 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-600 flex items-center justify-center mx-auto animate-pulse">
          <Sparkles className="w-6 h-6 animate-spin" />
        </div>
        <h3 className="font-bold text-slate-900 text-sm">{t.planViewer.generatingTitle}</h3>
        <p className="text-xs text-slate-500 max-w-md mx-auto">
          {t.planViewer.generatingDesc}
        </p>
      </div>
    );
  }

  if (!plan) {
    if (task.status === 'proposed') {
      return (
        <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-5 flex items-center justify-between flex-wrap gap-3 shadow-xs">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-100 border border-amber-200 text-amber-700 flex items-center justify-center shrink-0">
              <Clock className="w-5 h-5" />
            </div>
            <div className="space-y-0.5">
              <h3 className="font-bold text-amber-950 text-sm">{t.planViewer.proposedTitle}</h3>
              <p className="text-xs text-amber-800">{t.planViewer.proposedDesc}</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {onApproveProposed ? (
              <>
                <button
                  onClick={onApproveProposed}
                  disabled={isProposedActionLoading}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {isProposedActionLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Check className="w-3.5 h-3.5" />
                  )}
                  <span>{t.actionControls.approveProposedBtn}</span>
                </button>
                {onRejectProposed && (
                  <button
                    onClick={onRejectProposed}
                    disabled={isProposedActionLoading}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    <span>{t.actionControls.rejectProposedBtn}</span>
                  </button>
                )}
              </>
            ) : (
              <button
                onClick={scrollToActionControls}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
              >
                <span>{t.planViewer.goToApprovalBtn}</span>
                <ArrowDown className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      );
    }

    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center space-y-4 shadow-xs">
        <div className="w-12 h-12 rounded-xl bg-slate-100 border border-slate-200 text-slate-500 flex items-center justify-center mx-auto">
          <Layers className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h3 className="font-bold text-slate-900 text-sm">{t.planViewer.emptyTitle}</h3>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            {t.planViewer.emptyDesc}
          </p>
        </div>
        <button
          onClick={onGeneratePlan}
          className="inline-flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-xs font-semibold shadow-xs transition-all cursor-pointer"
        >
          <Sparkles className="w-4 h-4" />
          <span>{t.planViewer.generateBtn}</span>
        </button>
      </div>
    );
  }

  const isAnalysisOnly = task.execution_mode === 'analysis_only';
  const isAnalysisCompleted = task.status === 'analysis_completed';
  const isApproved =
    task.status === 'approved' ||
    task.status === 'analysis_completed' ||
    task.status === 'patch_ready' ||
    task.status === 'pr_created' ||
    task.status === 'merged_deploying' ||
    task.status === 'healed_verified' ||
    task.status === 'auto_rolled_back' ||
    Boolean(plan.selected_option);
  const isRejected = task.status === 'rejected';

  return (
    <div className="space-y-4">
      {plan.is_fallback && (
        <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 flex items-start gap-3 shadow-xs">
          <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1 min-w-0">
            <p className="text-xs font-bold text-amber-950">
              {t.criticalAnalysis.fallbackBannerTitle}
            </p>
            <p className="text-xs text-amber-800 leading-relaxed">
              {t.criticalAnalysis.fallbackBannerDesc}
            </p>
            {plan.fallback_reason && (
              <p className="text-[11px] font-mono text-amber-900/80 bg-amber-100/70 border border-amber-200 rounded px-2 py-1 break-words">
                {plan.fallback_reason}
              </p>
            )}
          </div>
        </div>
      )}

      {/* Top Header Card: Summary & Scope */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-500" />
            <h3 className="font-mono text-xs font-bold text-slate-900 uppercase tracking-wider">
              {t.planViewer.planTitle}
            </h3>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            {isAnalysisOnly && (
              <span className="inline-flex items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold">
                <ShieldCheck className="w-3 h-3" />
                {t.criticalAnalysis.readOnlyBadge}
              </span>
            )}
            {(plan.total_tokens ?? 0) > 0 && (
              <span
                title={format(t.criticalAnalysis.tokenUsageTooltip, {
                  model: plan.model_used || '-',
                  prompt: (plan.prompt_tokens ?? 0).toLocaleString(),
                  completion: (plan.completion_tokens ?? 0).toLocaleString(),
                })}
                className="inline-flex items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-semibold"
              >
                <Activity className="w-3 h-3 text-amber-600" />
                {format(t.criticalAnalysis.tokenUsageBadge, {
                  tokens: (plan.total_tokens ?? 0).toLocaleString(),
                })}
              </span>
            )}
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold">
              {format(t.planViewer.teamRecommendation, { option: plan.recommendation })}
            </span>
            <button
              type="button"
              onClick={handleExportMarkdown}
              disabled={isExporting}
              className="inline-flex items-center gap-1 text-[11px] font-mono px-2.5 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-300 font-semibold transition-colors cursor-pointer disabled:opacity-50"
            >
              <Download className="w-3 h-3" />
              <span>{isExporting ? t.criticalAnalysis.exportingBtn : t.criticalAnalysis.exportMarkdownBtn}</span>
            </button>
            {isAnalysisCompleted && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-600 text-white font-bold">
                {t.criticalAnalysis.analysisCompletedBadge}
              </span>
            )}
            {isApproved && !isAnalysisCompleted && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold">
                {format(t.planViewer.approvedBadge, {
                  option: plan.selected_option || selectedOptionId,
                })}
              </span>
            )}
            {isRejected && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">
                {t.planViewer.rejectedBadge}
              </span>
            )}
          </div>
        </div>

        <div className="p-3 bg-slate-50 border border-slate-200/80 rounded-lg text-xs text-slate-700 leading-relaxed font-sans">
          <span className="font-bold text-slate-900 block mb-1">
            {t.planViewer.problemSummaryLabel}
          </span>
          {plan.problem_summary}
        </div>

        {/* Knowns vs Unknowns */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          <div className="p-3 bg-emerald-50/50 border border-emerald-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              <span>{t.planViewer.knownsTitle}</span>
            </div>
            {plan.knowns.length > 0 ? (
              <ul className="text-[11px] text-emerald-800 space-y-1 pl-4 list-disc">
                {plan.knowns.map((k, idx) => (
                  <li key={idx}>{k}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-emerald-700/70 italic">{t.planViewer.emptyListFallback}</p>
            )}
          </div>

          <div className="p-3 bg-amber-50/50 border border-amber-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
              <HelpCircle className="w-3.5 h-3.5 text-amber-600" />
              <span>{t.planViewer.unknownsTitle}</span>
            </div>
            {plan.unknowns.length > 0 ? (
              <ul className="text-[11px] text-amber-800 space-y-1 pl-4 list-disc">
                {plan.unknowns.map((u, idx) => (
                  <li key={idx}>{u}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-amber-700/70 italic">{t.planViewer.emptyListFallback}</p>
            )}
          </div>
        </div>
      </div>

      {/* Middle Section: 3 Comparative Options (A, B, C) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h4 className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-2">
            <Layers className="w-4 h-4 text-indigo-600" />
            <span>{t.planViewer.optionsTitle}</span>
          </h4>
          {!isApproved && !isRejected && (
            <span className="text-[11px] text-slate-500 font-sans">{t.planViewer.optionsHint}</span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {plan.options.map((opt) => {
            const isSelected = selectedOptionId === opt.id;
            const isRecommended = plan.recommendation.includes(opt.id);

            return (
              <div
                key={opt.id}
                onClick={() => !isApproved && !isRejected && setSelectedOptionId(opt.id)}
                className={`relative rounded-xl border p-4 transition-all flex flex-col justify-between ${
                  isSelected
                    ? 'bg-indigo-50/30 border-indigo-500 shadow-sm ring-2 ring-indigo-500/20'
                    : 'bg-white border-slate-200 hover:border-slate-300'
                } ${isApproved || isRejected ? 'cursor-default' : 'cursor-pointer'}`}
              >
                {/* Header */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`w-6 h-6 rounded-full flex items-center justify-center font-bold text-xs shrink-0 ${
                          isSelected ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-700'
                        }`}
                      >
                        {opt.id}
                      </span>
                      <span className="font-bold text-xs text-slate-900">{opt.title}</span>
                    </div>
                    {isRecommended && (
                      <span className="text-[10px] bg-amber-100 text-amber-800 font-semibold px-2 py-0.5 rounded-full border border-amber-200 flex items-center gap-1 shrink-0">
                        <Sparkles className="w-3 h-3" /> {t.planViewer.recommendedBadge}
                      </span>
                    )}
                  </div>

                  {/* Steps */}
                  <div className="space-y-1 pt-1">
                    <span className="text-[10px] font-mono font-bold text-slate-500 uppercase">
                      {t.planViewer.stepsLabel}
                    </span>
                    <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
                      {opt.steps.map((st, i) => (
                        <li key={i}>{st}</li>
                      ))}
                    </ul>
                  </div>

                  {/* Affected Files */}
                  {opt.affected_files && opt.affected_files.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <span className="text-[10px] font-mono font-bold text-slate-500 uppercase">
                        {t.planViewer.affectedFilesLabel}
                      </span>
                      <div className="flex flex-wrap gap-1">
                        {opt.affected_files.map((f, i) => (
                          <span
                            key={i}
                            className="text-[10px] font-mono bg-slate-100 text-slate-800 px-1.5 py-0.5 rounded border border-slate-200 flex items-center gap-1 truncate max-w-[200px]"
                            title={f}
                          >
                            <FileCode2 className="w-3 h-3 text-slate-500 shrink-0" />
                            <span className="truncate">{f}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Footer of option card */}
                <div className="pt-3 mt-3 border-t border-slate-100 space-y-1.5 text-[11px]">
                  <div className="flex items-center justify-between text-slate-600">
                    <span className="flex items-center gap-1 font-mono">
                      <Clock className="w-3 h-3 text-slate-400" /> {t.planViewer.effortLabel}
                    </span>
                    <span className="font-semibold text-slate-800">{opt.estimated_effort}</span>
                  </div>
                  <div className="text-slate-600">
                    <span className="font-mono text-slate-500">{t.planViewer.risksLabel} </span>
                    <span className="text-amber-700">{opt.risks}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Impact Assessment Table */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2.5">
        <h4 className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-600" />
          <span>{t.planViewer.impactTitle}</span>
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">
              {t.planViewer.impactFunctionality}
            </span>
            <span className="text-slate-800 font-medium">{plan.impact.functionality}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">
              {t.planViewer.impactDataIntegrity}
            </span>
            <span className="text-slate-800 font-medium">{plan.impact.data_integrity}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">
              {t.planViewer.impactPerformance}
            </span>
            <span className="text-slate-800 font-medium">{plan.impact.performance}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">
              {t.planViewer.impactSecurity}
            </span>
            <span className="text-slate-800 font-medium">{plan.impact.security}</span>
          </div>
        </div>
      </div>

      {/* Test Suggestions from QA & Questions for Owner */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2">
          <span className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
            <Shield className="w-4 h-4 text-indigo-600" />
            <span>{t.planViewer.qaSuggestionsTitle}</span>
          </span>
          {plan.test_suggestions.length > 0 ? (
            <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
              {plan.test_suggestions.map((ts, idx) => (
                <li key={idx}>{ts}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-400 italic">{t.planViewer.emptyListFallback}</p>
          )}
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2">
          <span className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
            <HelpCircle className="w-4 h-4 text-amber-600" />
            <span>{t.planViewer.ownerQuestionsTitle}</span>
          </span>
          {plan.questions_for_owner.length > 0 ? (
            <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
              {plan.questions_for_owner.map((q, idx) => (
                <li key={idx}>{q}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-400 italic">{t.planViewer.emptyListFallback}</p>
          )}
        </div>
      </div>

      {/* Mode 1: Critical Thinking Partner 5 Pillars */}
      <CriticalAnalysisPanels plan={plan} />

      {/* Decision Gate Actions Bar */}
      {!isApproved && !isRejected && (
        <div className="bg-slate-900 text-white rounded-xl p-4 shadow-md space-y-2">
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <div className="text-xs font-bold text-slate-200 flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" />
                <span>{t.planViewer.decisionBarTitle}</span>
              </div>
              <div className="text-[11px] text-slate-400">
                {t.planViewer.selectedOptionLabel}{' '}
                <span className="font-bold text-white">
                  {format(t.planViewer.optionPrefix, { option: selectedOptionId })}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              {isAnalysisOnly ? (
                <button
                  onClick={() => onDecide('complete_analysis', selectedOptionId)}
                  disabled={isDecideLoading}
                  className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 rounded-lg text-xs font-bold shadow-xs transition-all cursor-pointer disabled:opacity-50"
                >
                  {isDecideLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <ShieldCheck className="w-3.5 h-3.5" />
                  )}
                  <span>{t.criticalAnalysis.completeAnalysisBtn}</span>
                </button>
              ) : (
                <button
                  onClick={() => onDecide('approve', selectedOptionId)}
                  disabled={isDecideLoading}
                  className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 rounded-lg text-xs font-bold shadow-xs transition-all cursor-pointer disabled:opacity-50"
                >
                  {isDecideLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Check className="w-3.5 h-3.5" />
                  )}
                  <span>
                    {isDecideLoading
                      ? format(t.planViewer.approvingAndBuildingBtn, { option: selectedOptionId })
                      : format(t.planViewer.approveAndBuildBtn, { option: selectedOptionId })}
                  </span>
                </button>
              )}

              <button
                onClick={() => setShowRevisionModal(true)}
                disabled={isDecideLoading}
                className="inline-flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 px-3.5 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer disabled:opacity-50"
              >
                <MessageSquare className="w-3.5 h-3.5" />
                <span>{t.planViewer.requestRevisionBtn}</span>
              </button>

              <button
                onClick={() => onDecide('reject')}
                disabled={isDecideLoading}
                className="inline-flex items-center gap-1.5 bg-rose-950/60 hover:bg-rose-900 text-rose-300 border border-rose-800/80 px-3 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer disabled:opacity-50"
              >
                <XCircle className="w-3.5 h-3.5" />
                <span>{t.planViewer.rejectBtn}</span>
              </button>
            </div>
          </div>

          {isDecideLoading && (
            <div className="px-3 py-2 rounded-lg bg-emerald-950/60 border border-emerald-700/60 flex items-center gap-2 text-xs font-mono text-emerald-200">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-400 shrink-0" />
              <span>
                {format(t.planViewer.processingDecisionBanner, { option: selectedOptionId })}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Revision Modal Dialog */}
      {showRevisionModal && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 z-50"
          onClick={() => setShowRevisionModal(false)}
        >
          <div
            className="bg-white rounded-xl border border-slate-200 shadow-xl max-w-md w-full p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-sm">{t.planViewer.revisionModalTitle}</h3>
              <button
                onClick={() => setShowRevisionModal(false)}
                className="text-slate-400 hover:text-slate-600 cursor-pointer"
                aria-label={t.common.close}
              >
                ✕
              </button>
            </div>
            <p className="text-xs text-slate-600">{t.planViewer.revisionModalDesc}</p>
            <textarea
              value={revisionNotes}
              onChange={(e) => setRevisionNotes(e.target.value)}
              placeholder={t.planViewer.revisionPlaceholder}
              rows={4}
              className="w-full text-xs p-3 rounded-lg border border-slate-200 focus:outline-indigo-500 font-sans"
            />
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowRevisionModal(false)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100 cursor-pointer"
              >
                {t.common.cancel}
              </button>
              <button
                onClick={() => {
                  onDecide('revise', undefined, revisionNotes.trim());
                  setShowRevisionModal(false);
                  setRevisionNotes('');
                }}
                disabled={!revisionNotes.trim()}
                className="px-3.5 py-1.5 rounded-lg text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 cursor-pointer disabled:opacity-50"
              >
                {t.planViewer.sendRevisionBtn}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
