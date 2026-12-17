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
    className="inline-flex items-center text-slate-400 hover:text-slate-600 cursor-help shrink-0"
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
      return 'bg-emerald-50 text-emerald-700 border-emerald-200';
    case 'exploring':
    case 'merged_deploying':
      return 'bg-indigo-50 text-indigo-700 border-indigo-200';
    case 'plan_ready':
    case 'proposed':
      return 'bg-amber-50 text-amber-800 border-amber-200';
    case 'failed':
    case 'rejected':
    case 'auto_rolled_back':
      return 'bg-rose-50 text-rose-700 border-rose-200';
    default:
      return 'bg-slate-100 text-slate-700 border-slate-200';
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
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {t.rcaPanel.panelTitle}
          </h2>
        </div>

        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-slate-900">
            {t.rcaPanel.emptyTitle}
          </h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            {t.rcaPanel.emptySubtitle}
          </p>
        </div>

        <ol className="space-y-2.5">
          {guideSteps.map((step) => (
            <li
              key={step.num}
              className="flex items-start gap-2.5 p-2.5 rounded-lg bg-slate-50 border border-slate-200/80"
            >
              <span className="w-5 h-5 rounded-full bg-indigo-100 text-indigo-700 text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                {step.num}
              </span>
              <div className="space-y-0.5 min-w-0">
                <div className="text-xs font-semibold text-slate-800">
                  {step.title}
                </div>
                <p className="text-[11px] text-slate-600 leading-relaxed">
                  {step.desc}
                </p>
              </div>
            </li>
          ))}
        </ol>

        <button
          type="button"
          onClick={handleCreateTask}
          className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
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
              ? 'bg-rose-50 border-rose-200 text-rose-900'
              : vb.watchdog_verified
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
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
              <span className="px-1.5 py-0.5 rounded bg-white/70 border border-current/20 font-mono text-[10px]">
                sha:{vb.auto_merge.merged_sha.slice(0, 8)}
              </span>
            )}
          </div>
          {vb.auto_rollback && (
            <p className="text-[11px] font-mono">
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
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3.5">
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {t.rcaPanel.panelTitle}
          </h2>
          <span className="text-[11px] font-mono text-slate-400">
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
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-rose-50 border border-rose-200 text-rose-700">
                <AlertCircle className="w-3 h-3" />
                {t.rcaPanel.sentryAlertBadge}
              </span>
            )}
          </div>

          <h3 className="text-sm font-bold text-slate-900 leading-snug">
            {task.title}
          </h3>

          <div className="flex items-center gap-2 flex-wrap text-xs font-mono text-slate-600">
            <span className="text-slate-500 inline-flex items-center gap-1">
              <FileCode className="w-3.5 h-3.5" />
              {repoName}
            </span>
            {actualBranch && (
              <>
                <span className="text-slate-300">/</span>
                <span className="inline-flex items-center gap-1 text-emerald-700 font-medium bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
                  <GitBranch className="w-3 h-3" />
                  {actualBranch}
                </span>
              </>
            )}
          </div>
        </div>

        {/* Verification Score (Only shown when patch has real verification) */}
        {hasVerifiedPatch ? (
          <div className="p-3 bg-slate-50/80 border border-slate-200 rounded-lg space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                <span>{t.rcaPanel.confidenceScore}</span>
                <InfoTooltip text={t.rcaPanel.confidenceTooltip} />
              </div>
              <span className="text-xs font-mono font-bold text-emerald-700">
                {format(t.rcaPanel.verifiedBadge, { score: displayScore })}
              </span>
            </div>

            {vb && (
              <>
                <div className="h-2 bg-slate-200 rounded-full overflow-hidden flex">
                  <div
                    className="bg-emerald-500 h-full transition-all duration-300"
                    style={{ width: `${matchScore}%` }}
                    title={format(t.rcaPanel.matchScoreDynamic, { score: matchScore })}
                  />
                  <div
                    className="bg-indigo-500 h-full transition-all duration-300"
                    style={{ width: `${astScore}%` }}
                    title={format(t.rcaPanel.astScoreDynamic, { score: astScore })}
                  />
                  <div
                    className="bg-amber-500 h-full transition-all duration-300"
                    style={{ width: `${safetyScore}%` }}
                    title={format(t.rcaPanel.safetyScoreDynamic, { score: safetyScore })}
                  />
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-600 pt-0.5 flex-wrap gap-x-3 gap-y-1">
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    <span>{format(t.rcaPanel.matchScoreDynamic, { score: matchScore })}</span>
                    <InfoTooltip text={t.rcaPanel.matchScoreTooltip} />
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-indigo-500" />
                    <span>{format(t.rcaPanel.astScoreDynamic, { score: astScore })}</span>
                    <InfoTooltip text={t.rcaPanel.astScoreTooltip} />
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-amber-500" />
                    <span>{format(t.rcaPanel.safetyScoreDynamic, { score: safetyScore })}</span>
                    <InfoTooltip text={t.rcaPanel.safetyScoreTooltip} />
                  </span>
                </div>
              </>
            )}
          </div>
        ) : (
          <div className="p-3 bg-slate-50 border border-slate-200/80 rounded-lg flex items-start gap-2.5">
            <Clock className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
            <div className="space-y-0.5">
              <div className="text-xs font-semibold text-slate-700">
                {t.rcaPanel.verificationPendingTitle}
              </div>
              <p className="text-xs text-slate-500 leading-relaxed">
                {verificationPendingMessage}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Root Cause Summary Card */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
          <FileText className="w-4 h-4 text-indigo-600" />
          <span>{t.rcaPanel.synthesizedRcaTitle}</span>
          <InfoTooltip text={t.rcaPanel.synthesizedRcaTooltip} />
        </div>

        <p className="text-xs text-slate-700 leading-relaxed">{summary}</p>
      </div>

      {/* Real Verification Details & Affected Files (Only shown when real data exists) */}
      {showVerificationDetailsCard && (
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3">
          <div className="text-xs font-semibold text-slate-800">
            {t.rcaPanel.verificationDetailsTitle}
          </div>

          {checksLabel && (
            <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between text-xs">
              <span className="text-slate-600">{t.rcaPanel.automatedChecks}</span>
              <span className="font-mono font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                {checksLabel}
              </span>
            </div>
          )}

          {affectedFilesList.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs text-slate-600">
                <Shield className="w-3.5 h-3.5 text-indigo-600" />
                <span>{t.rcaPanel.affectedFiles}</span>
                <InfoTooltip text={t.rcaPanel.affectedFilesTooltip} />
              </div>
              <ul className="space-y-1">
                {affectedFilesList.map((filePath) => (
                  <li
                    key={filePath}
                    className="font-mono text-[11px] text-slate-700 bg-slate-50 px-2.5 py-1 rounded border border-slate-200 truncate"
                    title={filePath}
                  >
                    {filePath}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {vb?.error_message && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-1">
              <div className="font-semibold">{t.rcaPanel.verificationErrorLabel}</div>
              <p className="text-[11px] font-mono break-words">{vb.error_message}</p>
            </div>
          )}
        </div>
      )}

      {/* QA Reviewer Card */}
      {vb?.qa_review && (
        <div
          className={`bg-white border rounded-xl p-4 shadow-xs space-y-3 ${
            vb.qa_review.verdict === 'changes_requested'
              ? 'border-rose-300'
              : vb.qa_review.verdict === 'approved_with_warnings'
              ? 'border-amber-300'
              : 'border-emerald-200'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
              {vb.qa_review.verdict === 'changes_requested' ? (
                <ShieldAlert className="w-4 h-4 text-rose-600" />
              ) : (
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
              )}
              <span>{t.rcaPanel.qaGatekeeperTitle}</span>
              <InfoTooltip text={t.rcaPanel.qaGatekeeperTooltip} />
            </div>
            <span
              className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border ${
                vb.qa_review.verdict === 'changes_requested'
                  ? 'bg-rose-50 text-rose-700 border-rose-200'
                  : vb.qa_review.verdict === 'approved_with_warnings'
                  ? 'bg-amber-50 text-amber-800 border-amber-200'
                  : 'bg-emerald-50 text-emerald-700 border-emerald-200'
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
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-amber-50 text-amber-800 border-amber-200'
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
            <ul className="space-y-1 text-xs text-slate-700">
              {vb.qa_review.findings.map((finding, idx) => (
                <li key={idx} className="leading-relaxed">
                  • {finding}
                </li>
              ))}
            </ul>
          )}

          {vb.qa_review.suggested_tests.length > 0 && (
            <div className="pt-2 border-t border-slate-100 space-y-1.5">
              <div className="text-[11px] font-semibold text-slate-600">
                {t.rcaPanel.qaSuggestedTests}
              </div>
              <ul className="space-y-1 text-[11px] font-mono text-slate-700 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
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
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
        <button
          type="button"
          onClick={() => setIsTraceOpen(!isTraceOpen)}
          className="w-full px-4 py-2.5 bg-slate-50 hover:bg-slate-100/80 flex items-center justify-between text-xs font-semibold text-slate-800 transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-indigo-600" />
            <span>{format(t.rcaPanel.agentToolTraceTitle, { count: logs.length })}</span>
            <InfoTooltip text={t.rcaPanel.agentToolTraceTooltip} />
          </span>
          {isTraceOpen ? (
            <ChevronDown className="w-4 h-4 text-slate-400" />
          ) : (
            <ChevronRight className="w-4 h-4 text-slate-400" />
          )}
        </button>

        {isTraceOpen && (
          <div className="p-3 space-y-2 bg-slate-50/50 border-t border-slate-200">
            {logs.length === 0 ? (
              <p className="text-xs text-slate-500">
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
                    className="p-2.5 bg-white border border-slate-200 rounded-lg text-xs"
                  >
                    <div className="flex items-center justify-between gap-2 text-slate-500 text-[11px]">
                      <span className="font-mono font-semibold text-indigo-700">
                        {t.common.step} #{log.step_number}: {log.tool_name}
                      </span>
                      <span className="font-mono text-[10px]">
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
                        <pre className="p-2 rounded bg-slate-50 border border-slate-200 text-[11px] font-mono text-slate-800 whitespace-pre-wrap break-all overflow-x-auto">
                          {formattedInput}
                        </pre>
                      ) : (
                        <div className="flex items-center justify-between gap-2 px-2 py-1 rounded bg-slate-50 group-hover:bg-slate-100 border border-slate-200/80 transition-colors">
                          <span className="text-slate-700 text-[11px] font-mono truncate">
                            {compactInput}
                          </span>
                          <span className="text-[10px] font-medium text-indigo-600 shrink-0">
                            {t.rcaPanel.expandDetail}
                          </span>
                        </div>
                      )}
                      {isExpanded && (
                        <span className="inline-block mt-1 text-[10px] font-medium text-indigo-600">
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
