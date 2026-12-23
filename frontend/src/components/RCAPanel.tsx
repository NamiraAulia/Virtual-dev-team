import React, { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Shield,
  ShieldCheck,
  ShieldAlert,
  Activity,
  FileCode,
  FileText,
  CheckCircle2,
  AlertTriangle,
  HelpCircle,
  Clock,
  Plus,
  GitBranch,
  AlertCircle,
} from 'lucide-react';
import type { Task, PatchRecord, TaskLogEntry, TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface RCAPanelProps {
  task: Task | undefined;
  patches: PatchRecord[];
  logs?: TaskLogEntry[];
  onNewTaskClick?: () => void;
}

const InfoTooltip: React.FC<{ text: string }> = ({ text }) => (
  <span
    title={text}
    aria-label={text}
    className="inline-flex items-center text-light-on-surface-variant hover:text-light-on-surface-variant cursor-help shrink-0"
  >
    <HelpCircle className="w-3.5 h-3.5" />
  </span>
);

const getStatusBadgeStyle = (status: TaskStatus): string => {
  switch (status) {
    case 'patch_ready':
    case 'approved':
    case 'pr_created':
    case 'healed_verified':
      return 'bg-success-container text-on-success-container border-light-outline-variant';
    case 'exploring':
    case 'merged_deploying':
      return 'bg-light-secondary-container text-light-primary border-light-outline-variant';
    case 'plan_ready':
    case 'proposed':
      return 'bg-warning-container text-on-warning-container border-light-outline-variant';
    case 'failed':
    case 'rejected':
    case 'auto_rolled_back':
      return 'bg-light-error-container text-light-error border-light-error';
    default:
      return 'bg-light-surface-container text-light-on-surface border-light-outline-variant';
  }
};

export const RCAPanel: React.FC<RCAPanelProps> = ({
  task,
  patches,
  logs = [],
  onNewTaskClick,
}) => {
  const { t, format } = useLanguage();
  const [isTraceOpen, setIsTraceOpen] = useState(false);
  const [expandedLogs, setExpandedLogs] = useState<Record<string, boolean>>({});

  const handleCreateTask = () => {
    if (onNewTaskClick) {
      onNewTaskClick();
      return;
    }
    window.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'n', ctrlKey: true, bubbles: true }),
    );
  };

  const toggleLogExpanded = (logId: string) => {
    setExpandedLogs((prev) => ({ ...prev, [logId]: !prev[logId] }));
  };

  if (!task) {
    const guideSteps = [
      {
        num: '1',
        title: t.rcaPanel.emptyStep1Title,
        desc: t.rcaPanel.emptyStep1Desc,
      },
      {
        num: '2',
        title: t.rcaPanel.emptyStep2Title,
        desc: t.rcaPanel.emptyStep2Desc,
      },
      {
        num: '3',
        title: t.rcaPanel.emptyStep3Title,
        desc: t.rcaPanel.emptyStep3Desc,
      },
    ];

    return (
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-4">
        <div className="flex items-center justify-between border-b border-light-outline-variant/40 pb-3">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant">
            {t.rcaPanel.panelTitle}
          </h2>
        </div>

        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-light-on-surface">
            {t.rcaPanel.emptyTitle}
          </h3>
          <p className="text-xs text-light-on-surface-variant leading-relaxed">
            {t.rcaPanel.emptySubtitle}
          </p>
        </div>

        <ol className="space-y-2.5">
          {guideSteps.map((step) => (
            <li
              key={step.num}
              className="flex items-start gap-2.5 p-2.5 rounded-lg bg-light-surface-container-low border border-light-outline-variant"
            >
              <span className="w-5 h-5 rounded-full bg-light-secondary-container text-light-primary text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                {step.num}
              </span>
              <div className="space-y-0.5 min-w-0">
                <div className="text-xs font-semibold text-light-on-surface">
                  {step.title}
                </div>
                <p className="text-[11px] text-light-on-surface-variant leading-relaxed">
                  {step.desc}
                </p>
              </div>
            </li>
          ))}
        </ol>

        <button
          type="button"
          onClick={handleCreateTask}
          className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-lg bg-light-primary hover:bg-light-primary-container text-white text-xs font-semibold pixel-shadow transition-colors cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>{t.rcaPanel.emptyCtaButton}</span>
        </button>
      </div>
    );
  }

  const patch = patches[0];
  const fallbackByStatus =
    task.status === 'patch_ready' ||
    task.status === 'approved' ||
    task.status === 'pr_created' ||
    task.status === 'merged_deploying' ||
    task.status === 'healed_verified' ||
    task.status === 'auto_rolled_back'
      ? t.rcaPanel.defaultPatchSummary
      : task.status === 'exploring'
      ? t.rcaPanel.investigationInProgress
      : task.status === 'proposed'
      ? task.description || t.rcaPanel.proposedAwaitingApproval
      : task.status === 'plan_ready'
      ? t.rcaPanel.planReadyAwaitingDecision
      : task.status === 'analysis_completed'
      ? t.criticalAnalysis.analysisCompletedRcaSummary
      : task.status === 'rejected' || task.status === 'failed'
      ? t.rcaPanel.executionHalted
      : t.rcaPanel.pendingAwaitingRun;

  const summary = task.summary || patch?.summary || patch?.explanation || fallbackByStatus;

  const vb = task.verification_breakdown;
  const isPreVerificationStatus =
    task.status === 'pending' ||
    task.status === 'proposed' ||
    task.status === 'plan_ready';
  const hasVerifiedPatch = Boolean(
    !isPreVerificationStatus &&
      (vb || (task.confidence_score != null && patches.length > 0)),
  );

  const displayScore = task.confidence_score ?? vb?.confidence_score ?? 0;
  const matchScore = vb?.exact_match_score ?? 0;
  const astScore = vb?.ast_score ?? 0;
  const safetyScore = vb?.safety_score ?? 0;

  const checksLabel =
    vb && vb.checks_total > 0
      ? `${vb.checks_passed}/${vb.checks_total} (${Math.round(
          (vb.checks_passed / vb.checks_total) * 100,
        )}%)`
      : null;

  const affectedFilesList =
    vb?.checked_files && vb.checked_files.length > 0
      ? vb.checked_files
      : patches.length > 0
      ? Array.from(new Set(patches.map((p) => p.file_path)))
      : [];

  const shortTaskId = task.id.slice(0, 8).toUpperCase();
  const repoName = task.repo_full_name.split('/')[1] || task.repo_full_name;
  const actualBranch =
    vb?.auto_merge?.branch ||
    (!isPreVerificationStatus && (patches.length > 0 || Boolean(task.pr_number))
      ? `fix/patch-${shortTaskId.toLowerCase()}`
      : null);

  const isSentry =
    task.source === 'sentry' ||
    task.description.toLowerCase().includes('sentry') ||
    task.title.toLowerCase().includes('sentry');

  const statusLabel = t.taskList.statuses[task.status] || task.status;

  const verificationPendingMessage =
    task.status === 'exploring'
      ? t.rcaPanel.verificationExploringDesc
      : task.status === 'failed' || task.status === 'rejected'
      ? t.rcaPanel.verificationHaltedDesc
      : t.rcaPanel.verificationPendingDesc;

  const showVerificationDetailsCard = Boolean(
    hasVerifiedPatch &&
      (checksLabel || affectedFilesList.length > 0 || vb?.error_message),
  );

  return (
    <div className="space-y-4">
      {/* Post-Deploy Autonomous Watchdog Banner */}
      {(vb?.auto_merge || vb?.auto_rollback || vb?.watchdog_verified) && (
        <div
          className={`rounded-xl border p-3.5 text-xs space-y-1.5 ${
            vb.auto_rollback
              ? 'bg-light-error-container border-light-error text-rose-900'
              : vb.watchdog_verified
              ? 'bg-success-container border-light-outline-variant text-emerald-900'
              : 'bg-sky-50 border-sky-200 text-sky-900'
          }`}
        >
          <div className="font-semibold flex items-center justify-between gap-2">
            <span>
              {vb.auto_rollback
                ? t.rcaPanel.watchdogRollbackTitle
                : vb.watchdog_verified
                ? t.rcaPanel.watchdogVerifiedTitle
                : t.rcaPanel.watchdogActiveTitle}
            </span>
            {vb.auto_merge?.merged_sha && (
              <span className="px-1.5 py-0.5 rounded bg-light-surface-container-lowest/70 border border-current/20 font-code text-[10px]">
                sha:{vb.auto_merge.merged_sha.slice(0, 8)}
              </span>
            )}
          </div>
          {vb.auto_rollback && (
            <p className="text-[11px] font-code">
              Revert SHA: {vb.auto_rollback.revert_sha?.slice(0, 8) || t.common.na} —{' '}
              {vb.auto_rollback.error_title}
            </p>
          )}
          {vb.watchdog_verified && (
            <p className="text-[11px]">
              {format(t.rcaPanel.watchdogVerifiedDesc, {
                minutes: vb.watchdog_verified.window_minutes ?? 20,
              })}
            </p>
          )}
        </div>
      )}

      {/* Panel Header, Task Identity & Verification Status */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-3.5">
        <div className="flex items-center justify-between gap-2 border-b border-light-outline-variant/40 pb-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant">
            {t.rcaPanel.panelTitle}
          </h2>
          <span className="text-[11px] font-code text-light-on-surface-variant">
            #T-{shortTaskId}
          </span>
        </div>

        <div className="space-y-2">
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border ${getStatusBadgeStyle(
                task.status,
              )}`}
            >
              {statusLabel}
            </span>
            {isSentry && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-light-error-container border border-light-error text-light-error">
                <AlertCircle className="w-3 h-3" />
                {t.rcaPanel.sentryAlertBadge}
              </span>
            )}
          </div>

          <h3 className="text-sm font-bold text-light-on-surface leading-snug">
            {task.title}
          </h3>

          <div className="flex items-center gap-2 flex-wrap text-xs font-code text-light-on-surface-variant">
            <span className="text-light-on-surface-variant inline-flex items-center gap-1">
              <FileCode className="w-3.5 h-3.5" />
              {repoName}
            </span>
            {actualBranch && (
              <>
                <span className="text-light-on-surface-variant/60">/</span>
                <span className="inline-flex items-center gap-1 text-on-success-container font-medium bg-success-container px-1.5 py-0.5 rounded border border-light-outline-variant">
                  <GitBranch className="w-3 h-3" />
                  {actualBranch}
                </span>
              </>
            )}
          </div>
        </div>

        {/* Verification Score (Only shown when patch has real verification) */}
        {hasVerifiedPatch ? (
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-light-on-surface">
                <ShieldCheck className="w-4 h-4 text-success" />
                <span>{t.rcaPanel.confidenceScore}</span>
                <InfoTooltip text={t.rcaPanel.confidenceTooltip} />
              </div>
              <span className="text-xs font-code font-bold text-on-success-container">
                {format(t.rcaPanel.verifiedBadge, { score: displayScore })}
              </span>
            </div>

            {vb && (
              <>
                <div className="h-2 bg-light-surface-container-high rounded-full overflow-hidden flex">
                  <div
                    className="bg-success-container0 h-full transition-all duration-300"
                    style={{ width: `${matchScore}%` }}
                    title={format(t.rcaPanel.matchScoreDynamic, { score: matchScore })}
                  />
                  <div
                    className="bg-light-secondary-container0 h-full transition-all duration-300"
                    style={{ width: `${astScore}%` }}
                    title={format(t.rcaPanel.astScoreDynamic, { score: astScore })}
                  />
                  <div
                    className="bg-warning-container0 h-full transition-all duration-300"
                    style={{ width: `${safetyScore}%` }}
                    title={format(t.rcaPanel.safetyScoreDynamic, { score: safetyScore })}
                  />
                </div>

                <div className="flex items-center justify-between text-[11px] text-light-on-surface-variant pt-0.5 flex-wrap gap-x-3 gap-y-1">
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-success-container0" />
                    <span>{format(t.rcaPanel.matchScoreDynamic, { score: matchScore })}</span>
                    <InfoTooltip text={t.rcaPanel.matchScoreTooltip} />
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-light-secondary-container0" />
                    <span>{format(t.rcaPanel.astScoreDynamic, { score: astScore })}</span>
                    <InfoTooltip text={t.rcaPanel.astScoreTooltip} />
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-warning-container0" />
                    <span>{format(t.rcaPanel.safetyScoreDynamic, { score: safetyScore })}</span>
                    <InfoTooltip text={t.rcaPanel.safetyScoreTooltip} />
                  </span>
                </div>
              </>
            )}
          </div>
        ) : (
          <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-lg flex items-start gap-2.5">
            <Clock className="w-4 h-4 text-light-on-surface-variant shrink-0 mt-0.5" />
            <div className="space-y-0.5">
              <div className="text-xs font-semibold text-light-on-surface">
                {t.rcaPanel.verificationPendingTitle}
              </div>
              <p className="text-xs text-light-on-surface-variant leading-relaxed">
                {verificationPendingMessage}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Root Cause Summary Card */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-light-on-surface">
          <FileText className="w-4 h-4 text-light-primary" />
          <span>{t.rcaPanel.synthesizedRcaTitle}</span>
          <InfoTooltip text={t.rcaPanel.synthesizedRcaTooltip} />
        </div>

        <p className="text-xs text-light-on-surface leading-relaxed">{summary}</p>
      </div>

      {/* Real Verification Details & Affected Files (Only shown when real data exists) */}
      {showVerificationDetailsCard && (
        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow space-y-3">
          <div className="text-xs font-semibold text-light-on-surface">
            {t.rcaPanel.verificationDetailsTitle}
          </div>

          {checksLabel && (
            <div className="p-2.5 bg-light-surface-container-low border border-light-outline-variant rounded-lg flex items-center justify-between text-xs">
              <span className="text-light-on-surface-variant">{t.rcaPanel.automatedChecks}</span>
              <span className="font-code font-semibold text-on-success-container bg-success-container px-2 py-0.5 rounded border border-light-outline-variant">
                {checksLabel}
              </span>
            </div>
          )}

          {affectedFilesList.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs text-light-on-surface-variant">
                <Shield className="w-3.5 h-3.5 text-light-primary" />
                <span>{t.rcaPanel.affectedFiles}</span>
                <InfoTooltip text={t.rcaPanel.affectedFilesTooltip} />
              </div>
              <ul className="space-y-1">
                {affectedFilesList.map((filePath) => (
                  <li
                    key={filePath}
                    className="font-code text-[11px] text-light-on-surface bg-light-surface-container-low px-2.5 py-1 rounded border border-light-outline-variant truncate"
                    title={filePath}
                  >
                    {filePath}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {vb?.error_message && (
            <div className="p-2.5 rounded-lg bg-light-error-container border border-light-error text-xs text-light-on-error-container space-y-1">
              <div className="font-semibold">{t.rcaPanel.verificationErrorLabel}</div>
              <p className="text-[11px] font-code break-words">{vb.error_message}</p>
            </div>
          )}
        </div>
      )}

      {/* QA Reviewer Card */}
      {vb?.qa_review && (
        <div
          className={`bg-light-surface-container-lowest border rounded-xl p-4 pixel-shadow space-y-3 ${
            vb.qa_review.verdict === 'changes_requested'
              ? 'border-light-error'
              : vb.qa_review.verdict === 'approved_with_warnings'
              ? 'border-light-outline-variant'
              : 'border-light-outline-variant'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-light-on-surface">
              {vb.qa_review.verdict === 'changes_requested' ? (
                <ShieldAlert className="w-4 h-4 text-light-error" />
              ) : (
                <ShieldCheck className="w-4 h-4 text-success" />
              )}
              <span>{t.rcaPanel.qaGatekeeperTitle}</span>
              <InfoTooltip text={t.rcaPanel.qaGatekeeperTooltip} />
            </div>
            <span
              className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border ${
                vb.qa_review.verdict === 'changes_requested'
                  ? 'bg-light-error-container text-light-error border-light-error'
                  : vb.qa_review.verdict === 'approved_with_warnings'
                  ? 'bg-warning-container text-on-warning-container border-light-outline-variant'
                  : 'bg-success-container text-on-success-container border-light-outline-variant'
              }`}
            >
              {vb.qa_review.verdict === 'changes_requested'
                ? t.rcaPanel.qaChangesRequested
                : vb.qa_review.verdict === 'approved_with_warnings'
                ? t.rcaPanel.qaWarnings
                : t.rcaPanel.qaApproved}{' '}
              ({vb.qa_review.qa_score}%)
            </span>
          </div>

          <div className="flex flex-wrap gap-1.5 text-[11px]">
            {[
              { label: t.rcaPanel.qaPlanAlignment, ok: vb.qa_review.plan_alignment_passed },
              { label: t.rcaPanel.qaSecurityAudit, ok: vb.qa_review.security_passed },
              { label: t.rcaPanel.qaDiffHygiene, ok: vb.qa_review.hygiene_passed },
            ].map((item) => (
              <span
                key={item.label}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border ${
                  item.ok
                    ? 'bg-success-container text-on-success-container border-light-outline-variant'
                    : 'bg-warning-container text-on-warning-container border-light-outline-variant'
                }`}
              >
                {item.ok ? (
                  <CheckCircle2 className="w-3 h-3" />
                ) : (
                  <AlertTriangle className="w-3 h-3" />
                )}
                {item.label}
              </span>
            ))}
          </div>

          {vb.qa_review.findings.length > 0 && (
            <ul className="space-y-1 text-xs text-light-on-surface">
              {vb.qa_review.findings.map((finding, idx) => (
                <li key={idx} className="leading-relaxed">
                  • {finding}
                </li>
              ))}
            </ul>
          )}

          {vb.qa_review.health_delta && (
            <div className="pt-2 border-t border-light-outline-variant/40 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="text-[11px] font-semibold text-light-on-surface-variant">
                {t.rcaPanel.healthDeltaTitle} ({vb.qa_review.health_delta.category})
              </div>
              <div className="flex items-center gap-2">
                <span className="font-code text-[11px] px-2 py-0.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
                  {vb.qa_review.health_delta.before_count} → {vb.qa_review.health_delta.after_count}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border ${
                    vb.qa_review.health_delta.resolved
                      ? 'bg-success-container text-on-success-container border-light-outline-variant'
                      : 'bg-light-error-container text-light-error border-light-error'
                  }`}
                >
                  {vb.qa_review.health_delta.resolved
                    ? t.rcaPanel.healthDeltaResolved
                    : t.rcaPanel.healthDeltaRemaining}
                </span>
              </div>
            </div>
          )}

          {(vb.sandbox_test || vb.sandbox) && (() => {
            const sb = vb.sandbox_test || vb.sandbox;
            if (!sb) return null;
            const isTimeout = 'stage' in sb && sb.stage === 'timeout';
            const sbPassed = Boolean(sb.passed);
            const cmdText = Array.isArray(sb.command) ? sb.command.join(' ') : sb.command;
            return (
              <div className="pt-2 border-t border-light-outline-variant/40 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-light-on-surface-variant">
                    {t.rcaPanel.sandboxTestTitle}
                  </span>
                  <div className="flex items-center gap-2">
                    {typeof sb.duration_ms === 'number' && (
                      <span className="text-[10px] font-code text-light-on-surface-variant">
                        {(sb.duration_ms / 1000).toFixed(1)}s
                      </span>
                    )}
                    <span
                      className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border ${
                        sbPassed
                          ? 'bg-success-container text-on-success-container border-light-outline-variant'
                          : isTimeout
                          ? 'bg-warning-container text-on-warning-container border-light-outline-variant'
                          : 'bg-light-error-container text-light-error border-light-error'
                      }`}
                    >
                      {sbPassed
                        ? t.rcaPanel.sandboxPassed
                        : isTimeout
                        ? t.rcaPanel.sandboxTimeout
                        : t.rcaPanel.sandboxFailed}
                    </span>
                  </div>
                </div>
                {cmdText && (
                  <div className="text-[10px] font-code text-light-on-surface-variant truncate">
                    {cmdText}
                  </div>
                )}
              </div>
            );
          })()}

          {vb.qa_review.suggested_tests.length > 0 && (
            <div className="pt-2 border-t border-light-outline-variant/40 space-y-1.5">
              <div className="text-[11px] font-semibold text-light-on-surface-variant">
                {t.rcaPanel.qaSuggestedTests}
              </div>
              <ul className="space-y-1 text-[11px] font-code text-light-on-surface bg-light-surface-container-low p-2.5 rounded-lg border border-light-outline-variant">
                {vb.qa_review.suggested_tests.map((testItem, idx) => (
                  <li key={idx} className="leading-relaxed">
                    {idx + 1}. {testItem}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Collapsible Diagnostics: AI Step History with expandable JSON inputs */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl overflow-hidden pixel-shadow">
        <button
          type="button"
          onClick={() => setIsTraceOpen(!isTraceOpen)}
          className="w-full px-4 py-2.5 bg-light-surface-container-low hover:bg-light-surface-container/80 flex items-center justify-between text-xs font-semibold text-light-on-surface transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-light-primary" />
            <span>{format(t.rcaPanel.agentToolTraceTitle, { count: logs.length })}</span>
            <InfoTooltip text={t.rcaPanel.agentToolTraceTooltip} />
          </span>
          {isTraceOpen ? (
            <ChevronDown className="w-4 h-4 text-light-on-surface-variant" />
          ) : (
            <ChevronRight className="w-4 h-4 text-light-on-surface-variant" />
          )}
        </button>

        {isTraceOpen && (
          <div className="p-3 space-y-2 bg-light-surface-container-low border-t border-light-outline-variant">
            {logs.length === 0 ? (
              <p className="text-xs text-light-on-surface-variant">
                {t.rcaPanel.noToolsRecorded}
              </p>
            ) : (
              logs.map((log) => {
                const isExpanded = Boolean(expandedLogs[log.id]);
                const compactInput = JSON.stringify(log.tool_input);
                const formattedInput = JSON.stringify(log.tool_input, null, 2);

                return (
                  <div
                    key={log.id}
                    className="p-2.5 bg-light-surface-container-lowest border border-light-outline-variant rounded-lg text-xs"
                  >
                    <div className="flex items-center justify-between gap-2 text-light-on-surface-variant text-[11px]">
                      <span className="font-code font-semibold text-light-primary">
                        {t.common.step} #{log.step_number}: {log.tool_name}
                      </span>
                      <span className="font-code text-[10px]">
                        {new Date(log.created_at).toLocaleTimeString()}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => toggleLogExpanded(log.id)}
                      aria-expanded={isExpanded}
                      className="mt-1.5 w-full text-left group cursor-pointer"
                    >
                      {isExpanded ? (
                        <pre className="p-2 rounded bg-light-surface-container-low border border-light-outline-variant text-[11px] font-code text-light-on-surface whitespace-pre-wrap break-all overflow-x-auto">
                          {formattedInput}
                        </pre>
                      ) : (
                        <div className="flex items-center justify-between gap-2 px-2 py-1 rounded bg-light-surface-container-low group-hover:bg-light-surface-container border border-light-outline-variant transition-colors">
                          <span className="text-light-on-surface text-[11px] font-code truncate">
                            {compactInput}
                          </span>
                          <span className="text-[10px] font-medium text-light-primary shrink-0">
                            {t.rcaPanel.expandDetail}
                          </span>
                        </div>
                      )}
                      {isExpanded && (
                        <span className="inline-block mt-1 text-[10px] font-medium text-light-primary">
                          {t.rcaPanel.collapseDetail}
                        </span>
                      )}
                    </button>
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>
    </div>
  );
};
