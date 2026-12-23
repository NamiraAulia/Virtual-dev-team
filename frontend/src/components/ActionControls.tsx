import React, { useState } from 'react';
import {
  XCircle,
  Play,
  Loader2,
  Check,
  Download,
  ShieldCheck,
  ExternalLink,
  Lock,
  FolderGit2,
  GitPullRequest,
} from 'lucide-react';
import type { Task, PatchRecord, StandardPlan } from '../types';
import { useLanguage } from '../context/LanguageContext';
import { api } from '../api/client';

interface ActionControlsProps {
  task: Task | undefined;
  patches: PatchRecord[];
  plan?: StandardPlan | null;
  onRun: () => void;
  onApprove: (comment?: string) => void;
  onReject: (reason?: string) => void;
  onReset?: () => void;
  onVerifyPatches?: () => void;
  onApproveProposed?: () => void;
  onRejectProposed?: (reason?: string) => void;
  isRunLoading: boolean;
  isApproveLoading: boolean;
  isRejectLoading: boolean;
  isResetLoading?: boolean;
  isVerifyLoading?: boolean;
  isProposedActionLoading?: boolean;
}

export const ActionControls: React.FC<ActionControlsProps> = ({
  task,
  patches,
  plan,
  onRun,
  onApprove,
  onReject,
  onReset,
  onVerifyPatches,
  onApproveProposed,
  onRejectProposed,
  isRunLoading,
  isApproveLoading,
  isRejectLoading,
  isResetLoading = false,
  isVerifyLoading = false,
  isProposedActionLoading = false,
}) => {
  const { t, format } = useLanguage();
  const [isDownloadingPatch, setIsDownloadingPatch] = useState(false);
  const [downloadSuccess, setDownloadSuccess] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [showRejectInput, setShowRejectInput] = useState(false);

  if (!task) return null;

  const isAnyActionLoading =
    isRunLoading ||
    isApproveLoading ||
    isRejectLoading ||
    isResetLoading ||
    isProposedActionLoading ||
    isDownloadingPatch;

  const isProposed = task.status === 'proposed';
  const isExploring = task.status === 'exploring';
  const isPrDeployed =
    task.status === 'pr_created' ||
    task.status === 'merged_deploying' ||
    task.status === 'healed_verified';
  const hasSelectedOption = Boolean(plan?.selected_option);
  const isPlanReady = task.status === 'plan_ready' && !hasSelectedOption;
  const isAnalysisCompleted = task.status === 'analysis_completed';
  const isPlanApprovedAwaitingPatch =
    (task.status === 'approved' || (task.status === 'plan_ready' && hasSelectedOption)) &&
    patches.length === 0;
  const isRejected = task.status === 'rejected';
  const isFailed = task.status === 'failed';
  const isNeedsReview = task.status === 'needs_review';
  const isPending = task.status === 'pending' || isPlanApprovedAwaitingPatch;
  const isReady =
    !isExploring &&
    (task.status === 'patch_ready' || (task.status === 'approved' && patches.length > 0));

  const activePatches = patches.filter((p) => p.status !== 'rejected');
  const hasPatches = activePatches.length > 0;
  const qaReview = task.verification_breakdown?.qa_review;
  const isQaBlocked =
    isNeedsReview ||
    qaReview?.verdict === 'changes_requested' ||
    qaReview?.passed === false ||
    (task.summary ?? '').trimStart().startsWith('[Fallback Mode');
  const pipelineStep = isPrDeployed
    ? 5
    : isExploring
    ? 3
    : isReady || hasPatches
    ? 4
    : isPlanApprovedAwaitingPatch
    ? 3
    : isPlanReady || isAnalysisCompleted
    ? 2
    : isProposed
    ? 0
    : 1;

  const handleDownloadPatch = async () => {
    if (!hasPatches || isDownloadingPatch) return;
    setIsDownloadingPatch(true);
    try {
      await api.downloadPatch(task.id);
      setDownloadSuccess(true);
      setTimeout(() => setDownloadSuccess(false), 2000);
    } finally {
      setIsDownloadingPatch(false);
    }
  };

  const handleRejectConfirm = () => {
    onReject(rejectReason || 'Manual rejection by operator');
    setShowRejectInput(false);
    setRejectReason('');
  };

  return (
    <div
      id="action-controls-panel"
      className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-4"
    >
      {/* Top Header: Decision Gate Info */}
      <div className="flex items-start justify-between flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-light-secondary-container border border-light-outline-variant flex items-center justify-center text-light-primary shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-sm text-light-on-surface">
              {t.actionControls.decisionGateTitle}
            </h3>
            <p className="text-xs text-light-on-surface-variant font-body mt-0.5">
              {isAnalysisCompleted
                ? t.criticalAnalysis.analysisCompletedDesc
                : isPrDeployed
                ? t.actionControls.descApproved
                : isProposed
                ? t.actionControls.descProposed
                : isFailed
                ? t.actionControls.descFailed
                : isRejected
                ? t.actionControls.descRejected
                : isQaBlocked
                ? t.actionControls.descNeedsReview
                : isExploring
                ? t.actionControls.agentLoopExecuting
                : isReady || hasPatches
                ? t.actionControls.descReady
                : t.actionControls.descPending}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-code font-semibold bg-light-surface-container text-light-on-surface border border-light-outline-variant">
            <FolderGit2 className="w-3.5 h-3.5 text-light-primary" />
            <span>{task.repo_full_name}</span>
          </span>
          {isAnalysisCompleted ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-success text-white border border-emerald-700">
              {t.criticalAnalysis.analysisCompletedBadge}
            </span>
          ) : isPrDeployed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-success-container text-on-success-container border border-light-outline-variant">
              {t.actionControls.statusPrDeployed}
            </span>
          ) : isProposed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-warning-container text-on-warning-container border border-light-outline-variant">
              {t.actionControls.proposedBadge}
            </span>
          ) : isFailed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-light-error-container text-light-on-error-container border border-light-error">
              {t.actionControls.statusFailed}
            </span>
          ) : isRejected ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-light-error-container text-light-on-error-container border border-light-error">
              {t.actionControls.statusRejected}
            </span>
          ) : isQaBlocked ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-warning-container text-on-warning-container border border-amber-500">
              {t.actionControls.statusNeedsReview}
            </span>
          ) : isExploring ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-light-secondary-container text-light-on-secondary-container border border-light-outline-variant animate-pulse">
              {t.actionControls.statusAnalyzing}
            </span>
          ) : isReady || hasPatches ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-success-container text-on-success-container border border-light-outline-variant">
              {t.actionControls.statusReadyForSignOff}
            </span>
          ) : (
            <span className="px-2.5 py-1 rounded-md text-xs font-code font-bold bg-light-surface-container text-light-on-surface border border-light-outline-variant">
              {t.actionControls.statusPendingRun}
            </span>
          )}
        </div>
      </div>

      {/* Sequential Multi-Role Team Pipeline */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 text-[11px] font-code">
        {[
          { num: 1, label: t.actionControls.stepPlan },
          { num: 2, label: t.actionControls.stepDecide },
          { num: 3, label: t.actionControls.stepCode },
          { num: 4, label: t.actionControls.stepExport },
        ].map((step) => {
          const isDone = pipelineStep > step.num;
          const isCurrent = pipelineStep === step.num;
          return (
            <div
              key={step.num}
              className={`px-2 py-1.5 rounded-lg border text-center truncate ${
                isDone
                  ? 'bg-success-container border-light-outline-variant text-on-success-container font-semibold'
                  : isCurrent
                  ? 'bg-light-secondary-container border-light-outline-variant text-light-primary font-bold'
                  : 'bg-light-surface-container-low border-light-outline-variant text-light-on-surface-variant'
              }`}
            >
              {isDone ? '✓ ' : ''}{step.label}
            </div>
          );
        })}
      </div>

      {/* Global Action Loading Banner */}
      {isAnyActionLoading && (
        <div className="px-3.5 py-2.5 rounded-lg bg-light-secondary-container border border-light-outline-variant flex items-center gap-2 text-xs font-code text-light-on-secondary-container">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-light-primary shrink-0" />
          <span>
            {isProposedActionLoading
              ? t.actionControls.processingProposed
              : isApproveLoading
              ? t.actionControls.creatingDraftPrBtn
              : isRunLoading
              ? t.actionControls.launchingBtn
              : isDownloadingPatch
              ? t.actionControls.downloadingPatchBtn
              : t.actionControls.processingGeneric}
          </span>
        </div>
      )}

      {/* Main Actions Row */}
      <div className="pt-1">
        {isProposed ? (
          <div className="p-4 rounded-xl bg-warning-container border border-light-outline-variant space-y-3">
            <p className="text-xs text-on-warning-container font-medium">
              {t.actionControls.descProposed}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => onApproveProposed?.()}
                disabled={isProposedActionLoading}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-success hover:bg-light-primary-container text-white text-xs font-bold pixel-shadow cursor-pointer disabled:opacity-50"
              >
                {isProposedActionLoading ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Check className="w-3.5 h-3.5" />
                )}
                <span>{t.actionControls.approveProposedBtn}</span>
              </button>
              <button
                onClick={() => setShowRejectInput((prev) => !prev)}
                disabled={isProposedActionLoading}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-light-surface-container-lowest border border-light-error text-light-error hover:bg-light-error-container text-xs font-semibold cursor-pointer disabled:opacity-50"
              >
                <XCircle className="w-3.5 h-3.5" />
                <span>{t.actionControls.rejectProposedBtn}</span>
              </button>
            </div>
            {showRejectInput && (
              <div className="flex items-center gap-2 pt-1">
                <input
                  type="text"
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder={t.actionControls.rejectReasonPlaceholder}
                  className="flex-1 px-3 py-1.5 text-xs border border-light-outline-variant rounded-lg bg-light-surface-container-lowest text-light-on-surface focus:outline-none focus:ring-2 focus:ring-amber-400"
                />
                <button
                  onClick={() => {
                    onRejectProposed?.(rejectReason || undefined);
                    setShowRejectInput(false);
                    setRejectReason('');
                  }}
                  disabled={isProposedActionLoading}
                  className="px-3 py-1.5 rounded-lg bg-light-error hover:bg-light-on-error-container text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  {t.actionControls.confirmRejection}
                </button>
              </div>
            )}
          </div>
        ) : isAnalysisCompleted ? (
          <div className="p-4 rounded-xl bg-success-container border border-light-outline-variant flex items-center justify-between flex-wrap gap-3">
            <div className="flex items-center gap-2.5 text-xs font-medium text-emerald-900">
              <ShieldCheck className="w-4 h-4 text-success shrink-0" />
              <span>{t.criticalAnalysis.analysisCompletedDesc}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant text-on-success-container hover:bg-success-container text-xs font-semibold cursor-pointer disabled:opacity-50 shrink-0"
                title={t.actionControls.resetTooltip}
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetBtn}`}
              </button>
            )}
          </div>
        ) : isPlanReady && !hasPatches ? (
          <div className="w-full p-3.5 rounded-xl bg-warning-container border border-light-outline-variant text-on-warning-container text-xs font-medium flex items-center gap-2.5">
            <ShieldCheck className="w-4 h-4 text-warning shrink-0" />
            <span>{t.actionControls.waitingOwnerDecision}</span>
          </div>
        ) : isPending ? (
          <button
            onClick={onRun}
            disabled={isRunLoading}
            className="w-full flex items-center justify-center gap-2 bg-light-primary hover:bg-light-primary-container text-white font-bold py-3 px-4 rounded-xl text-sm transition-all pixel-shadow cursor-pointer disabled:opacity-50"
          >
            {isRunLoading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>{t.actionControls.launchingBtn}</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-white" />
                <span>
                  {isPlanApprovedAwaitingPatch
                    ? t.actionControls.startCoderBtn
                    : t.actionControls.startPlanBtn}
                </span>
              </>
            )}
          </button>
        ) : isExploring ? (
          <div className="w-full p-4 rounded-xl bg-light-secondary-container border border-light-outline-variant flex items-center justify-between flex-wrap gap-3 text-light-on-secondary-container text-xs font-code">
            <div className="flex items-center gap-2.5">
              <Loader2 className="w-4 h-4 animate-spin text-light-primary shrink-0" />
              <span>{t.actionControls.agentLoopExecuting}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container hover:text-light-error text-xs font-semibold pixel-shadow cursor-pointer disabled:opacity-50 shrink-0 transition-colors"
                title={t.actionControls.resetTooltip}
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetCancelBtn}`}
              </button>
            )}
          </div>
        ) : isPrDeployed ? (
          <div className="p-4 rounded-xl bg-success-container border border-light-outline-variant space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2 text-xs font-code text-emerald-900 font-bold">
                <Check className="w-4 h-4 text-success" />
                <span>
                  {task.pr_number
                    ? format(t.actionControls.prOpened, { pr: task.pr_number })
                    : t.actionControls.downloadPatchBtn}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleDownloadPatch}
                  disabled={isDownloadingPatch || !hasPatches}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-light-primary hover:bg-light-primary-container active:bg-indigo-800 text-white rounded-lg text-xs font-semibold pixel-shadow transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>{isDownloadingPatch ? t.actionControls.downloadingPatchBtn : t.actionControls.downloadPatchBtn}</span>
                </button>
                {task.pr_url && (
                  <a
                    href={task.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1.5 text-xs font-bold text-on-success-container hover:text-emerald-900 bg-light-surface-container-lowest px-3 py-1.5 rounded-lg border border-light-outline-variant pixel-shadow"
                  >
                    {t.actionControls.viewOnGithub}
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
                {onReset && (
                  <button
                    onClick={onReset}
                    disabled={isResetLoading}
                    className="px-2.5 py-1.5 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container text-xs font-semibold cursor-pointer"
                    title={t.actionControls.resetTooltip}
                  >
                    ↺ {t.actionControls.resetBtn}
                  </button>
                )}
              </div>
            </div>
          </div>
        ) : isRejected || isFailed ? (
          <div className="p-4 rounded-xl bg-light-error-container border border-light-error flex items-center justify-between flex-wrap gap-3">
            <div className="flex items-center gap-2.5 text-xs font-medium text-rose-900">
              <XCircle className="w-4 h-4 text-light-error shrink-0" />
              <span>{isFailed ? t.actionControls.descFailed : t.actionControls.descRejected}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-light-surface-container-lowest border border-light-error text-light-error hover:bg-light-error-container text-xs font-semibold cursor-pointer disabled:opacity-50 shrink-0"
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetBtn}`}
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            {(isQaBlocked || (hasPatches && task.status !== 'patch_ready')) && (
              <div className="p-3 rounded-xl bg-warning-container border border-amber-500 text-on-warning-container text-xs font-medium flex items-start justify-between gap-3 flex-wrap">
                <div className="flex items-start gap-2 flex-1 min-w-[200px]">
                  <Lock className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                  <span>{t.actionControls.prLockedByQa}</span>
                </div>
                {onVerifyPatches && hasPatches && !(task.summary ?? '').trimStart().startsWith('[Fallback Mode') && (
                  <button
                    onClick={onVerifyPatches}
                    disabled={isVerifyLoading || isAnyActionLoading}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-light-surface-container-lowest border border-amber-600 text-amber-900 hover:bg-amber-50 text-xs font-bold pixel-shadow cursor-pointer disabled:opacity-50 shrink-0"
                  >
                    {isVerifyLoading ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <ShieldCheck className="w-3.5 h-3.5" />
                    )}
                    <span>{isVerifyLoading ? t.actionControls.reverifyingPatchBtn : t.actionControls.reverifyPatchBtn}</span>
                  </button>
                )}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              {/* Primary Action: Create Draft PR on ai-fix/* branch */}
              <button
                onClick={() => onApprove()}
                disabled={isApproveLoading || isDownloadingPatch || isRejectLoading || !hasPatches || isQaBlocked || task.status !== 'patch_ready'}
                title={isQaBlocked ? t.actionControls.prLockedByQa : undefined}
                className="flex items-center justify-center gap-2 bg-success hover:bg-light-primary-container active:bg-emerald-800 text-white font-bold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all pixel-shadow cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isApproveLoading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>{t.actionControls.creatingDraftPrBtn}</span>
                  </>
                ) : (
                  <>
                    {isQaBlocked ? <Lock className="w-4 h-4" /> : <GitPullRequest className="w-4 h-4" />}
                    <span>{t.actionControls.createDraftPrBtn}</span>
                  </>
                )}
              </button>

              {/* Secondary Action: Download unified .patch */}
              <button
                onClick={handleDownloadPatch}
                disabled={isDownloadingPatch || isApproveLoading || isRejectLoading || !hasPatches}
                className="flex items-center justify-center gap-2 bg-light-surface-container-lowest hover:bg-light-surface-container-low border border-light-outline-variant text-light-on-surface font-semibold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all pixel-shadow cursor-pointer disabled:opacity-50"
              >
                {isDownloadingPatch ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>{t.actionControls.downloadingPatchBtn}</span>
                  </>
                ) : (
                  <>
                    <Download className="w-4 h-4" />
                    <span>{t.actionControls.downloadPatchBtn}</span>
                  </>
                )}
              </button>

              {/* Reject Action Button */}
              <button
                onClick={() => setShowRejectInput(!showRejectInput)}
                disabled={isDownloadingPatch || isRejectLoading}
                className="flex items-center justify-center gap-2 bg-light-surface-container-lowest hover:bg-light-error-container text-light-error border border-light-error font-bold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all pixel-shadow cursor-pointer disabled:opacity-50"
              >
                <XCircle className="w-4 h-4" />
                <span>{t.actionControls.rejectPatchBtn}</span>
              </button>
            </div>

            {/* Expandable Rejection Reason Input */}
            {showRejectInput && (
              <div className="p-3 bg-light-error-container/50 border border-light-error rounded-xl space-y-2">
                <input
                  type="text"
                  placeholder={t.actionControls.rejectReasonPlaceholder}
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="w-full text-xs p-2 rounded-lg bg-light-surface-container-lowest border border-light-error text-light-on-surface focus:outline-none focus:ring-1 focus:ring-rose-500"
                />
                <div className="flex justify-end gap-2">
                  <button
                    onClick={() => setShowRejectInput(false)}
                    className="px-3 py-1 rounded text-xs text-light-on-surface-variant hover:bg-light-surface-container cursor-pointer"
                  >
                    {t.common.cancel}
                  </button>
                  <button
                    onClick={handleRejectConfirm}
                    disabled={isRejectLoading}
                    className="px-3 py-1 bg-light-error text-white rounded text-xs font-bold hover:bg-light-on-error-container cursor-pointer"
                  >
                    {t.actionControls.confirmRejection}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Auxiliary Actions & Safety Footer */}
      <div className="pt-3 border-t border-light-outline-variant/40 flex items-center justify-between flex-wrap gap-2 text-xs font-code text-light-on-surface-variant">
        {hasPatches && !isReady && !isPrDeployed && !isRejected && !isFailed ? (
          <button
            onClick={handleDownloadPatch}
            disabled={isDownloadingPatch}
            className="flex items-center gap-1.5 hover:text-light-on-surface transition-colors cursor-pointer disabled:opacity-50"
          >
            {downloadSuccess ? (
              <Check className="w-3.5 h-3.5 text-success" />
            ) : (
              <Download className="w-3.5 h-3.5 text-light-on-surface-variant" />
            )}
            <span>{downloadSuccess ? t.actionControls.patchDownloaded : t.actionControls.downloadPatchBtn}</span>
          </button>
        ) : (
          <span />
        )}

        <div className="flex items-center gap-1.5 text-[11px] font-body text-light-on-surface-variant">
          <Lock className="w-3 h-3 shrink-0" />
          <span>{t.actionControls.engineerSignature}</span>
        </div>
      </div>
    </div>
  );
};
