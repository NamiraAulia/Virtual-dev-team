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

function formatShortPath(filePath: string): string {
  const parts = filePath.split('/').filter(Boolean);
  if (parts.length <= 2) return filePath;
  return `…/${parts.slice(-2).join('/')}`;
}

function formatCodeContent(content: string): React.ReactNode {
  if (!content.includes('/')) return content;
  const segments = content.split('/');
  return segments.map((seg, i) => (
    <React.Fragment key={i}>
      {i > 0 && (
        <>
          /<wbr />
        </>
      )}
      {seg}
    </React.Fragment>
  ));
}

function renderInlineMarkdown(text: string): React.ReactNode {
  if (!text) return text;
  const tokenRegex = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g;
  const parts = text.split(tokenRegex);
  return parts.map((part, idx) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
      const inner = part.slice(1, -1);
      return (
        <code
          key={idx}
          className="font-code text-[11px] bg-light-surface-container/80 text-light-primary px-1 rounded break-words"
        >
          {formatCodeContent(inner)}
        </code>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length >= 4) {
      return (
        <strong key={idx} className="font-semibold text-light-on-surface">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length >= 2) {
      return (
        <em key={idx} className="italic text-light-on-surface">
          {part.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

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
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-8 text-center space-y-3 pixel-shadow">
        <div className="w-12 h-12 rounded-xl bg-light-secondary-container border border-light-outline-variant text-light-primary flex items-center justify-center mx-auto animate-pulse">
          <Sparkles className="w-6 h-6 animate-spin" />
        </div>
        <h3 className="font-bold text-light-on-surface text-sm">{t.planViewer.generatingTitle}</h3>
        <p className="text-xs text-light-on-surface-variant max-w-md mx-auto">
          {t.planViewer.generatingDesc}
        </p>
      </div>
    );
  }

  if (!plan) {
    if (task.status === 'proposed') {
      return (
        <div className="bg-warning-container border border-light-outline-variant rounded-xl p-5 flex items-center justify-between flex-wrap gap-3 pixel-shadow">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-warning-container border border-light-outline-variant text-warning flex items-center justify-center shrink-0">
              <Clock className="w-5 h-5" />
            </div>
            <div className="space-y-0.5">
              <h3 className="font-bold text-on-warning-container text-sm">{t.planViewer.proposedTitle}</h3>
              <p className="text-xs text-on-warning-container">{t.planViewer.proposedDesc}</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {onApproveProposed ? (
              <>
                <button
                  onClick={onApproveProposed}
                  disabled={isProposedActionLoading}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-success hover:bg-light-primary-container text-white text-xs font-bold pixel-shadow cursor-pointer disabled:opacity-50"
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
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-light-surface-container-lowest border border-light-error text-light-error hover:bg-light-error-container text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    <span>{t.actionControls.rejectProposedBtn}</span>
                  </button>
                )}
              </>
            ) : (
              <button
                onClick={scrollToActionControls}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-warning hover:bg-amber-700 text-white text-xs font-semibold pixel-shadow transition-colors cursor-pointer"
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
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-8 text-center space-y-4 pixel-shadow">
        <div className="w-12 h-12 rounded-xl bg-light-surface-container border border-light-outline-variant text-light-on-surface-variant flex items-center justify-center mx-auto">
          <Layers className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h3 className="font-bold text-light-on-surface text-sm">{t.planViewer.emptyTitle}</h3>
          <p className="text-xs text-light-on-surface-variant max-w-md mx-auto">
            {t.planViewer.emptyDesc}
          </p>
        </div>
        <button
          onClick={onGeneratePlan}
          className="inline-flex items-center gap-2 bg-light-primary hover:bg-light-primary-container text-white px-4 py-2 rounded-lg text-xs font-semibold pixel-shadow transition-all cursor-pointer"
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
        <div className="bg-warning-container border border-light-outline-variant rounded-xl p-4 flex items-start gap-3 pixel-shadow">
          <AlertTriangle className="w-5 h-5 text-warning shrink-0 mt-0.5" />
          <div className="space-y-1 min-w-0">
            <p className="text-xs font-bold text-on-warning-container">
              {t.criticalAnalysis.fallbackBannerTitle}
            </p>
            <p className="text-xs text-on-warning-container leading-relaxed">
              {t.criticalAnalysis.fallbackBannerDesc}
            </p>
            {plan.fallback_reason && (
              <p className="text-[11px] font-code text-on-warning-container/80 bg-warning-container/70 border border-light-outline-variant rounded px-2 py-1 break-words">
                {plan.fallback_reason}
              </p>
            )}
          </div>
        </div>
      )}

      {/* Top Header Card: Summary & Scope */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-light-secondary-container0" />
            <h3 className="font-code text-xs font-bold text-light-on-surface uppercase tracking-wider">
              {t.planViewer.planTitle}
            </h3>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            {isAnalysisOnly && (
              <span className="inline-flex items-center gap-1 text-[11px] font-code px-2 py-0.5 rounded bg-success-container text-on-success-container border border-light-outline-variant font-semibold">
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
                className="inline-flex items-center gap-1 text-[11px] font-code px-2 py-0.5 rounded bg-warning-container text-on-warning-container border border-light-outline-variant font-semibold"
              >
                <Activity className="w-3 h-3 text-warning" />
                {format(t.criticalAnalysis.tokenUsageBadge, {
                  tokens: (plan.total_tokens ?? 0).toLocaleString(),
                })}
              </span>
            )}
            <span className="text-[11px] font-code px-2 py-0.5 rounded bg-light-secondary-container text-light-primary border border-light-outline-variant font-semibold">
              {format(t.planViewer.teamRecommendation, { option: plan.recommendation })}
            </span>
            <button
              type="button"
              onClick={handleExportMarkdown}
              disabled={isExporting}
              className="inline-flex items-center gap-1 text-[11px] font-code px-2.5 py-0.5 rounded bg-light-surface-container hover:bg-light-surface-container-high text-light-on-surface border border-light-outline-variant font-semibold transition-colors cursor-pointer disabled:opacity-50"
            >
              <Download className="w-3 h-3" />
              <span>{isExporting ? t.criticalAnalysis.exportingBtn : t.criticalAnalysis.exportMarkdownBtn}</span>
            </button>
            {isAnalysisCompleted && (
              <span className="text-[11px] font-code px-2 py-0.5 rounded bg-success text-white font-bold">
                {t.criticalAnalysis.analysisCompletedBadge}
              </span>
            )}
            {isApproved && !isAnalysisCompleted && (
              <span className="text-[11px] font-code px-2 py-0.5 rounded bg-success-container text-on-success-container border border-light-outline-variant font-bold">
                {format(t.planViewer.approvedBadge, {
                  option: plan.selected_option || selectedOptionId,
                })}
              </span>
            )}
            {isRejected && (
              <span className="text-[11px] font-code px-2 py-0.5 rounded bg-light-error-container text-light-error border border-light-error font-bold">
                {t.planViewer.rejectedBadge}
              </span>
            )}
          </div>
        </div>

        <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg text-xs text-light-on-surface leading-relaxed font-body">
          <span className="font-bold text-light-on-surface block mb-1">
            {t.planViewer.problemSummaryLabel}
          </span>
          {renderInlineMarkdown(plan.problem_summary)}
        </div>

        {/* Knowns vs Unknowns */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          <div className="p-3 bg-success-container/50 border border-emerald-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
              <CheckCircle2 className="w-3.5 h-3.5 text-success" />
              <span>{t.planViewer.knownsTitle}</span>
            </div>
            {plan.knowns.length > 0 ? (
              <ul className="text-[11px] text-on-success-container space-y-1 pl-4 list-disc">
                {plan.knowns.map((k, idx) => (
                  <li key={idx}>{renderInlineMarkdown(k)}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-on-success-container/70 italic">{t.planViewer.emptyListFallback}</p>
            )}
          </div>

          <div className="p-3 bg-warning-container/50 border border-amber-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-on-warning-container">
              <HelpCircle className="w-3.5 h-3.5 text-warning" />
              <span>{t.planViewer.unknownsTitle}</span>
            </div>
            {plan.unknowns.length > 0 ? (
              <ul className="text-[11px] text-on-warning-container space-y-1 pl-4 list-disc">
                {plan.unknowns.map((u, idx) => (
                  <li key={idx}>{renderInlineMarkdown(u)}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-warning/70 italic">{t.planViewer.emptyListFallback}</p>
            )}
          </div>
        </div>
      </div>

      {/* Middle Section: 3 Comparative Options (A, B, C) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h4 className="text-xs font-bold font-code text-light-on-surface uppercase tracking-wider flex items-center gap-2">
            <Layers className="w-4 h-4 text-light-primary" />
            <span>{t.planViewer.optionsTitle}</span>
          </h4>
          {!isApproved && !isRejected && (
            <span className="text-[11px] text-light-on-surface-variant font-body">{t.planViewer.optionsHint}</span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-stretch">
          {plan.options.map((opt) => {
            const isSelected = selectedOptionId === opt.id;
            const isRecommended = plan.recommendation.includes(opt.id);

            return (
              <div
                key={opt.id}
                onClick={() => !isApproved && !isRejected && setSelectedOptionId(opt.id)}
                className={`relative rounded-xl border p-4 transition-all flex flex-col justify-between min-w-0 pixel-shadow ${
                  isSelected
                    ? 'bg-light-secondary-container/30 border-light-primary ring-2 ring-indigo-500/20'
                    : 'bg-light-surface-container-lowest border-light-outline-variant hover:border-light-primary/60'
                } ${isApproved || isRejected ? 'cursor-default' : 'cursor-pointer'}`}
              >
                {/* Header */}
                <div className="space-y-3 min-w-0">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`w-6 h-6 rounded-full flex items-center justify-center font-bold text-xs shrink-0 ${
                          isSelected ? 'bg-light-primary text-white' : 'bg-light-surface-container text-light-on-surface border border-light-outline-variant'
                        }`}
                      >
                        {opt.id}
                      </span>
                      {isRecommended && (
                        <span className="text-[10px] bg-warning-container text-on-warning-container font-semibold px-2 py-0.5 rounded-full border border-light-outline-variant flex items-center gap-1 shrink-0">
                          <Sparkles className="w-3 h-3" /> {t.planViewer.recommendedBadge}
                        </span>
                      )}
                    </div>
                    <h5 className="font-bold text-xs text-light-on-surface leading-snug">
                      {opt.title}
                    </h5>
                  </div>

                  {/* Steps */}
                  <div className="space-y-1.5 pt-1 border-t border-light-outline-variant/40">
                    <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block pt-1">
                      {t.planViewer.stepsLabel}
                    </span>
                    <ul className="text-[11.5px] leading-relaxed text-light-on-surface space-y-1.5 pl-4 list-disc">
                      {opt.steps.map((st, i) => (
                        <li key={i} className="break-words">
                          {renderInlineMarkdown(st)}
                        </li>
                      ))}
                    </ul>
                  </div>

                  {/* Affected Files */}
                  {opt.affected_files && opt.affected_files.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block">
                        {t.planViewer.affectedFilesLabel}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {opt.affected_files.map((f, i) => (
                          <span
                            key={i}
                            className="text-[10px] font-code bg-light-surface-container text-light-on-surface px-1.5 py-0.5 rounded border border-light-outline-variant inline-flex items-center gap-1 max-w-full"
                            title={f}
                          >
                            <FileCode2 className="w-3 h-3 text-light-on-surface-variant shrink-0" />
                            <span className="truncate">{formatShortPath(f)}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Footer of option card */}
                <div className="pt-3 mt-4 border-t border-light-outline-variant/40 space-y-1.5 text-[11px]">
                  <div className="flex items-center justify-between gap-2 text-light-on-surface-variant">
                    <span className="flex items-center gap-1 font-code shrink-0">
                      <Clock className="w-3 h-3 text-light-on-surface-variant" /> {t.planViewer.effortLabel}
                    </span>
                    <span className="font-semibold text-light-on-surface text-right">{opt.estimated_effort}</span>
                  </div>
                  <div className="text-light-on-surface-variant leading-relaxed">
                    <span className="font-code text-light-on-surface-variant">{t.planViewer.risksLabel} </span>
                    <span className="text-warning">{renderInlineMarkdown(opt.risks)}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Impact Assessment Table */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-2.5">
        <h4 className="text-xs font-bold font-code text-light-on-surface uppercase tracking-wider flex items-center gap-2">
          <Activity className="w-4 h-4 text-success" />
          <span>{t.planViewer.impactTitle}</span>
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg space-y-1">
            <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block">
              {t.planViewer.impactFunctionality}
            </span>
            <span className="text-light-on-surface font-medium">{plan.impact.functionality}</span>
          </div>
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg space-y-1">
            <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block">
              {t.planViewer.impactDataIntegrity}
            </span>
            <span className="text-light-on-surface font-medium">{plan.impact.data_integrity}</span>
          </div>
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg space-y-1">
            <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block">
              {t.planViewer.impactPerformance}
            </span>
            <span className="text-light-on-surface font-medium">{plan.impact.performance}</span>
          </div>
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg space-y-1">
            <span className="text-[10px] font-code font-bold text-light-on-surface-variant uppercase block">
              {t.planViewer.impactSecurity}
            </span>
            <span className="text-light-on-surface font-medium">{plan.impact.security}</span>
          </div>
        </div>
      </div>

      {/* Test Suggestions from QA & Questions for Owner */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-2">
          <span className="text-xs font-bold font-code text-light-on-surface uppercase tracking-wider flex items-center gap-1.5">
            <Shield className="w-4 h-4 text-light-primary" />
            <span>{t.planViewer.qaSuggestionsTitle}</span>
          </span>
          {plan.test_suggestions.length > 0 ? (
            <ul className="text-xs text-light-on-surface space-y-1 pl-4 list-disc">
              {plan.test_suggestions.map((ts, idx) => (
                <li key={idx}>{ts}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-light-on-surface-variant italic">{t.planViewer.emptyListFallback}</p>
          )}
        </div>

        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-2">
          <span className="text-xs font-bold font-code text-light-on-surface uppercase tracking-wider flex items-center gap-1.5">
            <HelpCircle className="w-4 h-4 text-warning" />
            <span>{t.planViewer.ownerQuestionsTitle}</span>
          </span>
          {plan.questions_for_owner.length > 0 ? (
            <ul className="text-xs text-light-on-surface space-y-1 pl-4 list-disc">
              {plan.questions_for_owner.map((q, idx) => (
                <li key={idx}>{q}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-light-on-surface-variant italic">{t.planViewer.emptyListFallback}</p>
          )}
        </div>
      </div>

      {/* Mode 1: Critical Thinking Partner 5 Pillars */}
      <CriticalAnalysisPanels plan={plan} />

      {/* Decision Gate Actions Bar */}
      {!isApproved && !isRejected && (
        <div className="bg-light-inverse-surface text-white rounded-xl p-4 shadow-md space-y-2">
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <div className="text-xs font-bold text-slate-200 flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" />
                <span>{t.planViewer.decisionBarTitle}</span>
              </div>
              <div className="text-[11px] text-light-on-surface-variant">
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
                  className="inline-flex items-center gap-1.5 bg-success hover:bg-success-container0 text-white px-3.5 py-2 rounded-lg text-xs font-bold pixel-shadow transition-all cursor-pointer disabled:opacity-50"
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
                  className="inline-flex items-center gap-1.5 bg-success hover:bg-success-container0 text-white px-3.5 py-2 rounded-lg text-xs font-bold pixel-shadow transition-all cursor-pointer disabled:opacity-50"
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
            <div className="px-3 py-2 rounded-lg bg-emerald-950/60 border border-emerald-700/60 flex items-center gap-2 text-xs font-code text-emerald-200">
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
          className="fixed inset-0 bg-light-inverse-surface/60 backdrop-blur-xs flex items-center justify-center p-4 z-50"
          onClick={() => setShowRevisionModal(false)}
        >
          <div
            className="bg-light-surface-container-lowest rounded-xl border border-light-outline-variant shadow-xl max-w-md w-full p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-light-on-surface text-sm">{t.planViewer.revisionModalTitle}</h3>
              <button
                onClick={() => setShowRevisionModal(false)}
                className="text-light-on-surface-variant hover:text-light-on-surface-variant cursor-pointer"
                aria-label={t.common.close}
              >
                ✕
              </button>
            </div>
            <p className="text-xs text-light-on-surface-variant">{t.planViewer.revisionModalDesc}</p>
            <textarea
              value={revisionNotes}
              onChange={(e) => setRevisionNotes(e.target.value)}
              placeholder={t.planViewer.revisionPlaceholder}
              rows={4}
              className="w-full text-xs p-3 rounded-lg border border-light-outline-variant focus:outline-light-primary font-body"
            />
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowRevisionModal(false)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold text-light-on-surface-variant hover:bg-light-surface-container cursor-pointer"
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
                className="px-3.5 py-1.5 rounded-lg text-xs font-bold text-white bg-light-primary hover:bg-light-primary-container cursor-pointer disabled:opacity-50"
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
