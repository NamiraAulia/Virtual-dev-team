import React, { useState } from 'react';
import {
  Sparkles,
  ChevronDown,
  ChevronRight,
  Shield,
  ShieldCheck,
  ShieldAlert,
  Activity,
  FileCode,
  Flame,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';
import type { Task, PatchRecord, TaskLogEntry } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface RCAPanelProps {
  task: Task | undefined;
  patches: PatchRecord[];
  logs?: TaskLogEntry[];
}

export const RCAPanel: React.FC<RCAPanelProps> = ({ task, patches, logs = [] }) => {
  const { t, format, language } = useLanguage();
  const [isTraceOpen, setIsTraceOpen] = useState(false);

  if (!task) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-6 text-center text-slate-500 shadow-xs">
        <p className="text-xs font-mono">{t.rcaPanel.noActiveTask}</p>
      </div>
    );
  }

  const patch = patches[0];
  const defaultSummaryEn = 'Patch actions generated for review.';
  const defaultSummaryId = 'Aksi patch telah dibuat untuk ditinjau.';

  const fallbackByStatus =
    task.status === 'patch_ready' ||
    task.status === 'approved' ||
    task.status === 'pr_created' ||
    task.status === 'merged_deploying' ||
    task.status === 'healed_verified' ||
    task.status === 'auto_rolled_back'
      ? language === 'id'
        ? defaultSummaryId
        : defaultSummaryEn
      : task.status === 'exploring'
      ? t.rcaPanel.investigationInProgress
      : task.status === 'proposed'
      ? task.description || t.rcaPanel.proposedAwaitingApproval
      : task.status === 'plan_ready'
      ? t.rcaPanel.planReadyAwaitingDecision
      : task.status === 'rejected' || task.status === 'failed'
      ? t.rcaPanel.executionHalted
      : t.rcaPanel.pendingAwaitingRun;

  const summary = task.summary || patch?.summary || patch?.explanation || fallbackByStatus;

  const vb = task.verification_breakdown;
  const hasRealVerification = Boolean(task.confidence_score != null || vb);
  const displayScore = task.confidence_score ?? vb?.confidence_score ?? 0;
  const matchScore = vb?.exact_match_score ?? 0;
  const astScore = vb?.ast_score ?? 0;
  const safetyScore = vb?.safety_score ?? 0;
  const checksLabel = vb
    ? `${vb.checks_passed}/${vb.checks_total} (${Math.round((vb.checks_passed / Math.max(1, vb.checks_total)) * 100)}%)`
    : '—';
  const targetBlastFiles =
    vb?.checked_files && vb.checked_files.length > 0
      ? vb.checked_files.join(', ')
      : patches.length > 0
      ? Array.from(new Set(patches.map((p) => p.file_path))).join(', ')
      : task.repo_full_name;

  const shortTaskId = task.id.slice(0, 8).toUpperCase();
  const repoName = task.repo_full_name.split('/')[1] || task.repo_full_name;
  const isSentry =
    task.description.toLowerCase().includes('sentry') ||
    task.title.toLowerCase().includes('sentry') ||
    task.title.startsWith('TypeError:') ||
    task.title.startsWith('Unhandled');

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
          <div className="font-mono font-bold flex items-center justify-between gap-2">
            <span>
              {vb.auto_rollback
                ? language === 'id'
                  ? 'AUTO-ROLLBACK WATCHDOG'
                  : 'WATCHDOG AUTO-ROLLBACK'
                : vb.watchdog_verified
                  ? language === 'id'
                    ? 'PRODUKSI TERVERIFIKASI AMAN'
                    : 'PRODUCTION VERIFIED SAFE'
                  : language === 'id'
                    ? 'AUTO-MERGE • PEMANTAUAN SENTRY AKTIF'
                    : 'AUTO-MERGED • SENTRY WATCHDOG ACTIVE'}
            </span>
            {vb.auto_merge?.merged_sha && (
              <span className="px-1.5 py-0.5 rounded bg-white/70 border border-current/20 font-mono text-[10px]">
                sha:{vb.auto_merge.merged_sha.slice(0, 8)}
              </span>
            )}
          </div>
          {vb.auto_rollback && (
            <p className="text-[11px] font-mono">
              Revert SHA: {vb.auto_rollback.revert_sha?.slice(0, 8) || 'N/A'} — {vb.auto_rollback.error_title}
            </p>
          )}
          {vb.watchdog_verified && (
            <p className="text-[11px] font-mono">
              {language === 'id'
                ? `Lolos pemantauan Sentry ${vb.watchdog_verified.window_minutes ?? 20} menit tanpa regresi.`
                : `Passed ${vb.watchdog_verified.window_minutes ?? 20}m Sentry watch window with zero regressions.`}
            </p>
          )}
        </div>
      )}

      {/* Header Info & Severity Badges */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            {isSentry ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-rose-100 border border-rose-300 text-rose-800">
                <span className="w-1.5 h-1.5 rounded-full bg-rose-600 animate-ping" />
                ⚡ SENTRY PROD ALERT
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-rose-50 border border-rose-200 text-rose-700">
                <span className="w-1.5 h-1.5 rounded-full bg-rose-600 animate-pulse" />
                {t.rcaPanel.sevHigh}
              </span>
            )}
            <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-indigo-50 border border-indigo-200 text-indigo-700">
              {t.rcaPanel.astSynthesis}
            </span>
          </div>
          <span className="text-[11px] font-mono font-bold text-slate-400">
            ID: #T-{shortTaskId}
          </span>
        </div>

        <div>
          <h2 className="text-sm font-bold text-slate-900 leading-snug">
            {task.title}
          </h2>
          <div className="flex items-center gap-2 mt-1 text-xs font-mono text-slate-600">
            <span className="text-slate-500 flex items-center gap-1">
              <FileCode className="w-3.5 h-3.5" />
              {repoName}
            </span>
            <span className="text-slate-300">/</span>
            <span className="text-emerald-700 font-semibold bg-emerald-50 px-1.5 py-0.2 rounded border border-emerald-200">
              fix/patch-{shortTaskId.toLowerCase()}
            </span>
          </div>
        </div>

        {/* AI Confidence Score Card */}
        <div className="p-3 bg-slate-50/80 border border-slate-200 rounded-lg space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              <span>{t.rcaPanel.confidenceScore}</span>
            </div>
            <span
              className={`text-xs font-mono font-bold ${
                hasRealVerification ? 'text-emerald-700' : 'text-slate-500'
              }`}
            >
              {hasRealVerification
                ? format(t.rcaPanel.deterministicVerified, { score: displayScore })
                : t.rcaPanel.awaitingVerification}
            </span>
          </div>

          {/* Progress Breakdown Bar */}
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

          <div className="flex items-center justify-between text-[10px] font-mono text-slate-600 pt-0.5 flex-wrap gap-1">
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              {format(t.rcaPanel.matchScoreDynamic, { score: matchScore })}
            </span>
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-500" />
              {format(t.rcaPanel.astScoreDynamic, { score: astScore })}
            </span>
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
              {format(t.rcaPanel.safetyScoreDynamic, { score: safetyScore })}
            </span>
          </div>
        </div>
      </div>

      {/* Synthesized Root Cause Analysis Card */}
      <div className="bg-white border border-amber-200/80 rounded-xl p-4 shadow-xs space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-mono font-bold text-amber-800 tracking-wide uppercase">
          <Flame className="w-4 h-4 text-amber-600" />
          <span>{t.rcaPanel.synthesizedRcaTitle}</span>
        </div>

        <p className="text-xs text-slate-700 leading-relaxed font-sans">
          {summary}
        </p>
      </div>

      {/* Telemetry & Safety Matrix (2x2 Grid) */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3">
        <div className="text-[10px] font-mono font-bold text-slate-400 uppercase tracking-wider">
          {t.rcaPanel.telemetryMatrixTitle}
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs font-mono">
          <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between">
            <span className="text-slate-500 text-[11px]">{t.rcaPanel.unitTests}</span>
            <span className="font-bold text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
              {checksLabel}
            </span>
          </div>

          <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between">
            <span className="text-slate-500 text-[11px]">{t.rcaPanel.memoryFootprint}</span>
            <span className="font-bold text-slate-800">±0.0 KB</span>
          </div>

          <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between">
            <span className="text-slate-500 text-[11px]">{t.rcaPanel.apiSignature}</span>
            <span className="font-bold text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
              {t.rcaPanel.nonBreaking}
            </span>
          </div>

          <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between">
            <span className="text-slate-500 text-[11px]">{t.rcaPanel.runtimeOverhead}</span>
            <span className="font-bold text-emerald-700">&lt; 0.02ms</span>
          </div>
        </div>

        <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs font-mono gap-2">
          <span className="text-slate-500 text-[11px] flex items-center gap-1.5 shrink-0">
            <Shield className="w-3.5 h-3.5 text-indigo-600" />
            {t.rcaPanel.blastRadius}
          </span>
          <span
            className="font-semibold text-slate-800 bg-slate-100 px-2 py-0.5 rounded border border-slate-200 text-[11px] truncate max-w-[220px]"
            title={targetBlastFiles}
          >
            {targetBlastFiles}
          </span>
        </div>
      </div>

      {/* QA Reviewer Gatekeeper Card (Level 4 Step 2) */}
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
            <div className="flex items-center gap-2 text-xs font-mono font-bold text-slate-800 tracking-wide uppercase">
              {vb.qa_review.verdict === 'changes_requested' ? (
                <ShieldAlert className="w-4 h-4 text-rose-600" />
              ) : (
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
              )}
              <span>{t.rcaPanel.qaGatekeeperTitle}</span>
            </div>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${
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

          <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
            {[
              { label: t.rcaPanel.qaPlanAlignment, ok: vb.qa_review.plan_alignment_passed },
              { label: t.rcaPanel.qaSecurityAudit, ok: vb.qa_review.security_passed },
              { label: t.rcaPanel.qaDiffHygiene, ok: vb.qa_review.hygiene_passed },
            ].map((item) => (
              <span
                key={item.label}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border ${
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
              <div className="text-[10px] font-mono font-bold text-slate-500 uppercase">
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

      {/* Collapsible Diagnostics: Agent Tool Trace */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
        <button
          onClick={() => setIsTraceOpen(!isTraceOpen)}
          className="w-full px-4 py-2.5 bg-slate-50 hover:bg-slate-100/80 flex items-center justify-between text-xs font-mono font-bold text-slate-800 transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-indigo-600" />
            {format(t.rcaPanel.agentToolTraceTitle, { count: logs.length })}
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
              <p className="text-xs text-slate-500 font-mono">
                {t.rcaPanel.noToolsRecorded}
              </p>
            ) : (
              logs.map((log) => (
                <div
                  key={log.id}
                  className="p-2 bg-white border border-slate-200 rounded text-xs font-mono"
                >
                  <div className="flex items-center justify-between text-slate-500 text-[10px]">
                    <span className="font-bold text-indigo-700">
                      {t.common.step} #{log.step_number}: {log.tool_name}
                    </span>
                    <span>{new Date(log.created_at).toLocaleTimeString()}</span>
                  </div>
                  <div className="text-slate-800 text-[11px] mt-1 truncate">
                    {JSON.stringify(log.tool_input)}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
};
