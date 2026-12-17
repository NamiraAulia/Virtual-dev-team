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
import type { Task, PatchRecord } from '../types';
import { useLanguage } from '../context/LanguageContext';
import { api } from '../api/client';

interface ActionControlsProps {
  task: Task | undefined;
  patches: PatchRecord[];
  onRun: () => void;
  onApprove: (comment?: string) => void;
  onReject: (reason?: string) => void;
  onReset?: () => void;
  onApproveProposed?: () => void;
  onRejectProposed?: (reason?: string) => void;
  isRunLoading: boolean;
  isApproveLoading: boolean;
  isRejectLoading: boolean;
  isResetLoading?: boolean;
  isProposedActionLoading?: boolean;
}

export const ActionControls: React.FC<ActionControlsProps> = ({
  task,
  patches,
  onRun,
  onApprove,
  onReject,
  onReset,
  onApproveProposed,
  onRejectProposed,
  isRunLoading,
  isApproveLoading,
  isRejectLoading,
  isResetLoading = false,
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
  const isPlanReady = task.status === 'plan_ready';
  const isAnalysisCompleted = task.status === 'analysis_completed';
  const isPlanApprovedAwaitingPatch = task.status === 'approved' && patches.length === 0;
  const isRejected = task.status === 'rejected';
  const isFailed = task.status === 'failed';
  const isPending = task.status === 'pending' || isPlanApprovedAwaitingPatch;
  const isReady = task.status === 'patch_ready' || (task.status === 'approved' && patches.length > 0);

  const hasPatches = patches.length > 0;
  const pipelineStep = isPrDeployed
    ? 5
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
      className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-4"
    >
      {/* Top Header: Decision Gate Info */}
      <div className="flex items-start justify-between flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-indigo-50 border border-indigo-200 flex items-center justify-center text-indigo-600 shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-sm text-slate-900">
              {t.actionControls.decisionGateTitle}
            </h3>
            <p className="text-xs text-slate-500 font-sans mt-0.5">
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
                : isReady || hasPatches
                ? t.actionControls.descReady
                : t.actionControls.descPending}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-mono font-semibold bg-slate-100 text-slate-700 border border-slate-200">
            <FolderGit2 className="w-3.5 h-3.5 text-indigo-600" />
            <span>{task.repo_full_name}</span>
          </span>
          {isAnalysisCompleted ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-emerald-600 text-white border border-emerald-700">
              {t.criticalAnalysis.analysisCompletedBadge}
            </span>
          ) : isPrDeployed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
              {t.actionControls.statusPrDeployed}
            </span>
          ) : isProposed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200">
              {t.actionControls.proposedBadge}
            </span>
          ) : isFailed ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-rose-50 text-rose-800 border border-rose-200">
              {t.actionControls.statusFailed}
            </span>
          ) : isRejected ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-rose-50 text-rose-800 border border-rose-200">
              {t.actionControls.statusRejected}
            </span>
          ) : isReady || hasPatches ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
              {t.actionControls.statusReadyForSignOff}
            </span>
          ) : isExploring ? (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 animate-pulse">
              {t.actionControls.statusAnalyzing}
            </span>
          ) : (
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-bold bg-slate-100 text-slate-700 border border-slate-200">
              {t.actionControls.statusPendingRun}
            </span>
          )}
        </div>
      </div>

      {/* Sequential Multi-Role Team Pipeline */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 text-[11px] font-mono">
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
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-700 font-semibold'
                  : isCurrent
                  ? 'bg-indigo-50 border-indigo-300 text-indigo-700 font-bold'
                  : 'bg-slate-50 border-slate-200 text-slate-400'
              }`}
            >
              {isDone ? '✓ ' : ''}{step.label}
            </div>
          );
        })}
      </div>

      {/* Global Action Loading Banner */}
      {isAnyActionLoading && (
        <div className="px-3.5 py-2.5 rounded-lg bg-indigo-50 border border-indigo-200 flex items-center gap-2 text-xs font-mono text-indigo-800">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600 shrink-0" />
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
          <div className="p-4 rounded-xl bg-amber-50/70 border border-amber-200 space-y-3">
            <p className="text-xs text-amber-900 font-medium">
              {t.actionControls.descProposed}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => onApproveProposed?.()}
                disabled={isProposedActionLoading}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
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
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 text-xs font-semibold cursor-pointer disabled:opacity-50"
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
                  className="flex-1 px-3 py-1.5 text-xs border border-amber-300 rounded-lg bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-amber-400"
                />
                <button
                  onClick={() => {
                    onRejectProposed?.(rejectReason || undefined);
                    setShowRejectInput(false);
                    setRejectReason('');
                  }}
                  disabled={isProposedActionLoading}
                  className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  {t.actionControls.confirmRejection}
                </button>
              </div>
            )}
          </div>
        ) : isAnalysisCompleted ? (
          <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between flex-wrap gap-3">
            <div className="flex items-center gap-2.5 text-xs font-medium text-emerald-900">
              <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>{t.criticalAnalysis.analysisCompletedDesc}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-white border border-emerald-300 text-emerald-800 hover:bg-emerald-100 text-xs font-semibold cursor-pointer disabled:opacity-50 shrink-0"
                title={t.actionControls.resetTooltip}
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetBtn}`}
              </button>
            )}
          </div>
        ) : isPlanReady && !hasPatches ? (
          <div className="w-full p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs font-medium flex items-center gap-2.5">
            <ShieldCheck className="w-4 h-4 text-amber-600 shrink-0" />
            <span>{t.actionControls.waitingOwnerDecision}</span>
          </div>
        ) : isPending ? (
          <button
            onClick={onRun}
            disabled={isRunLoading}
            className="w-full flex items-center justify-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white font-bold py-3 px-4 rounded-xl text-sm transition-all shadow-xs cursor-pointer disabled:opacity-50"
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
          <div className="w-full p-4 rounded-xl bg-indigo-50/70 border border-indigo-200 flex items-center justify-between flex-wrap gap-3 text-indigo-800 text-xs font-mono">
            <div className="flex items-center gap-2.5">
              <Loader2 className="w-4 h-4 animate-spin text-indigo-600 shrink-0" />
              <span>{t.actionControls.agentLoopExecuting}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-white border border-slate-300 text-slate-700 hover:bg-slate-100 hover:text-rose-600 text-xs font-semibold shadow-xs cursor-pointer disabled:opacity-50 shrink-0 transition-colors"
                title={t.actionControls.resetTooltip}
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetCancelBtn}`}
              </button>
            )}
          </div>
        ) : isPrDeployed ? (
          <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2 text-xs font-mono text-emerald-900 font-bold">
                <Check className="w-4 h-4 text-emerald-600" />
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
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 active:bg-indigo-800 text-white rounded-lg text-xs font-semibold shadow-xs transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>{isDownloadingPatch ? t.actionControls.downloadingPatchBtn : t.actionControls.downloadPatchBtn}</span>
                </button>
                {task.pr_url && (
                  <a
                    href={task.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1.5 text-xs font-bold text-emerald-700 hover:text-emerald-900 bg-white px-3 py-1.5 rounded-lg border border-emerald-200 shadow-xs"
                  >
                    {t.actionControls.viewOnGithub}
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
                {onReset && (
                  <button
                    onClick={onReset}
                    disabled={isResetLoading}
                    className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-300 text-slate-700 hover:bg-slate-100 text-xs font-semibold cursor-pointer"
                    title={t.actionControls.resetTooltip}
                  >
                    ↺ {t.actionControls.resetBtn}
                  </button>
                )}
              </div>
            </div>
          </div>
        ) : isRejected || isFailed ? (
          <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between flex-wrap gap-3">
            <div className="flex items-center gap-2.5 text-xs font-medium text-rose-900">
              <XCircle className="w-4 h-4 text-rose-600 shrink-0" />
              <span>{isFailed ? t.actionControls.descFailed : t.actionControls.descRejected}</span>
            </div>
            {onReset && (
              <button
                onClick={onReset}
                disabled={isResetLoading}
                className="px-3 py-1.5 rounded-lg bg-white border border-rose-300 text-rose-700 hover:bg-rose-100 text-xs font-semibold cursor-pointer disabled:opacity-50 shrink-0"
              >
                {isResetLoading ? t.actionControls.resettingBtn : `↺ ${t.actionControls.resetBtn}`}
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              {/* Primary Action: Create Draft PR on ai-fix/* branch */}
              <button
                onClick={() => onApprove()}
                disabled={isApproveLoading || isDownloadingPatch || isRejectLoading || !hasPatches}
                className="flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 active:bg-emerald-800 text-white font-bold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all shadow-xs cursor-pointer disabled:opacity-50"
              >
                {isApproveLoading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>{t.actionControls.creatingDraftPrBtn}</span>
                  </>
                ) : (
                  <>
                    <GitPullRequest className="w-4 h-4" />
                    <span>{t.actionControls.createDraftPrBtn}</span>
                  </>
                )}
              </button>

              {/* Secondary Action: Download unified .patch */}
              <button
                onClick={handleDownloadPatch}
                disabled={isDownloadingPatch || isApproveLoading || isRejectLoading || !hasPatches}
                className="flex items-center justify-center gap-2 bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 font-semibold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all shadow-xs cursor-pointer disabled:opacity-50"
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
                className="flex items-center justify-center gap-2 bg-white hover:bg-rose-50 text-rose-700 border border-rose-200 font-bold py-3 px-4 rounded-xl text-xs sm:text-sm transition-all shadow-xs cursor-pointer disabled:opacity-50"
              >
                <XCircle className="w-4 h-4" />
                <span>{t.actionControls.rejectPatchBtn}</span>
              </button>
            </div>

            {/* Expandable Rejection Reason Input */}
            {showRejectInput && (
              <div className="p-3 bg-rose-50/50 border border-rose-200 rounded-xl space-y-2">
                <input
                  type="text"
                  placeholder={t.actionControls.rejectReasonPlaceholder}
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="w-full text-xs p-2 rounded-lg bg-white border border-rose-200 text-slate-800 focus:outline-none focus:ring-1 focus:ring-rose-500"
                />
                <div className="flex justify-end gap-2">
                  <button
                    onClick={() => setShowRejectInput(false)}
                    className="px-3 py-1 rounded text-xs text-slate-600 hover:bg-slate-100 cursor-pointer"
                  >
                    {t.common.cancel}
                  </button>
                  <button
                    onClick={handleRejectConfirm}
                    disabled={isRejectLoading}
                    className="px-3 py-1 bg-rose-600 text-white rounded text-xs font-bold hover:bg-rose-700 cursor-pointer"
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
      <div className="pt-3 border-t border-slate-100 flex items-center justify-between flex-wrap gap-2 text-xs font-mono text-slate-500">
        {hasPatches && !isReady && !isPrDeployed && !isRejected && !isFailed ? (
          <button
            onClick={handleDownloadPatch}
            disabled={isDownloadingPatch}
            className="flex items-center gap-1.5 hover:text-slate-900 transition-colors cursor-pointer disabled:opacity-50"
          >
            {downloadSuccess ? (
              <Check className="w-3.5 h-3.5 text-emerald-600" />
            ) : (
              <Download className="w-3.5 h-3.5 text-slate-400" />
            )}
            <span>{downloadSuccess ? t.actionControls.patchDownloaded : t.actionControls.downloadPatchBtn}</span>
          </button>
        ) : (
          <span />
        )}

        <div className="flex items-center gap-1.5 text-[11px] font-sans text-slate-400">
          <Lock className="w-3 h-3 shrink-0" />
          <span>{t.actionControls.engineerSignature}</span>
        </div>
      </div>
    </div>
  );
};
