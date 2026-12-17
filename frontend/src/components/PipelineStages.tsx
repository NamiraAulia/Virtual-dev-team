import React from 'react';
import {
  CheckCircle2,
  ClipboardList,
  Code2,
  Search,
  GitPullRequest,
  Clock,
  XCircle,
} from 'lucide-react';
import type { TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface PipelineStagesProps {
  status: TaskStatus | undefined;
  hasPatches: boolean;
  hasPr: boolean;
}

export const PipelineStages: React.FC<PipelineStagesProps> = ({
  status,
  hasPatches,
  hasPr,
}) => {
  const { t, format } = useLanguage();

  // Determine state of each stage strictly from real task state
  const isPostPr =
    status === 'pr_created' ||
    status === 'merged_deploying' ||
    status === 'healed_verified';
  const isTerminated =
    status === 'rejected' ||
    status === 'failed' ||
    status === 'auto_rolled_back';
  const isStage1Done = Boolean(status);
  const isStage2Active = status === 'exploring';
  const isStage2Done =
    !isTerminated &&
    (status === 'plan_ready' ||
      status === 'patch_ready' ||
      status === 'approved' ||
      isPostPr);
  const isStage3Active =
    !isTerminated &&
    (status === 'plan_ready' ||
      ((status === 'patch_ready' || hasPatches) &&
        !hasPr &&
        status !== 'approved' &&
        !isPostPr));
  const isStage3Done =
    !isTerminated && (status === 'approved' || isPostPr || hasPr);
  const isStage4Done =
    !isTerminated && (status === 'approved' || isPostPr || hasPr);
  const isStage4Active = !isTerminated && status === 'patch_ready' && !hasPr;

  return (
    <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
      {/* Step 1: Task Selected */}
      <div
        className={`p-3 rounded-xl border flex items-center gap-3 transition-all ${
          isStage1Done
            ? 'bg-white border-emerald-200 shadow-xs'
            : 'bg-slate-50/70 border-slate-200 opacity-80'
        }`}
      >
        <div
          className={`w-8 h-8 rounded-lg border flex items-center justify-center shrink-0 ${
            isStage1Done
              ? 'bg-emerald-50 border-emerald-200 text-emerald-600'
              : 'bg-slate-100 border-slate-200 text-slate-400'
          }`}
        >
          {isStage1Done ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          ) : (
            <ClipboardList className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              {format(t.stages.stepLabel, { num: 1 })}
            </span>
            <span
              className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${
                isStage1Done
                  ? 'text-emerald-700 bg-emerald-50 border-emerald-100'
                  : 'text-slate-500 bg-slate-100 border-slate-200'
              }`}
            >
              {isStage1Done ? t.stages.statusDone : t.stages.statusPending}
            </span>
          </div>
          <div className="font-semibold text-xs text-slate-900 truncate mt-0.5">
            {t.stages.stage01.title}
          </div>
          <div className="text-[11px] text-slate-500 truncate">
            {isStage1Done ? t.stages.stage01.desc : t.stages.stage01.descEmpty}
          </div>
        </div>
      </div>

      {/* Step 2: Analysis & Plan */}
      <div
        className={`p-3 rounded-xl border flex items-center gap-3 transition-all ${
          isStage2Active
            ? 'bg-indigo-50/70 border-indigo-300 shadow-xs ring-2 ring-indigo-500/20'
            : isTerminated
            ? 'bg-rose-50/40 border-rose-200'
            : isStage2Done
            ? 'bg-white border-emerald-200 shadow-xs'
            : 'bg-slate-50/60 border-slate-200 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 border ${
            isStage2Active
              ? 'bg-indigo-100 border-indigo-300 text-indigo-700 animate-pulse'
              : isTerminated
              ? 'bg-rose-50 border-rose-200 text-rose-600'
              : isStage2Done
              ? 'bg-emerald-50 border-emerald-200 text-emerald-600'
              : 'bg-slate-100 border-slate-200 text-slate-400'
          }`}
        >
          {isTerminated ? (
            <XCircle className="w-4 h-4 text-rose-600" />
          ) : isStage2Done ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          ) : (
            <Code2 className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              {format(t.stages.stepLabel, { num: 2 })}
            </span>
            <span
              className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${
                isStage2Active
                  ? 'text-indigo-700 bg-indigo-100 border-indigo-200 animate-pulse'
                  : isTerminated
                  ? 'text-rose-700 bg-rose-50 border-rose-200'
                  : isStage2Done
                  ? 'text-emerald-700 bg-emerald-50 border-emerald-100'
                  : 'text-slate-500 bg-slate-100 border-slate-200'
              }`}
            >
              {isStage2Active
                ? t.stages.statusActive
                : isTerminated
                ? t.stages.statusHalted
                : isStage2Done
                ? t.stages.statusDone
                : t.stages.statusPending}
            </span>
          </div>
          <div className="font-semibold text-xs text-slate-900 truncate mt-0.5">
            {t.stages.stage02.title}
          </div>
          <div className="text-[11px] text-slate-500 truncate">
            {t.stages.stage02.desc}
          </div>
        </div>
      </div>

      {/* Step 3: Patch & QA Review */}
      <div
        className={`p-3 rounded-xl border flex items-center gap-3 transition-all ${
          isStage3Active
            ? 'bg-indigo-50/60 border-indigo-300 shadow-xs'
            : isStage3Done
            ? 'bg-white border-emerald-200 shadow-xs'
            : 'bg-slate-50/60 border-slate-200 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 border ${
            isStage3Active
              ? 'bg-indigo-100 border-indigo-300 text-indigo-700'
              : isStage3Done
              ? 'bg-emerald-50 border-emerald-200 text-emerald-600'
              : 'bg-slate-100 border-slate-200 text-slate-400'
          }`}
        >
          {isStage3Done ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          ) : (
            <Search className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              {format(t.stages.stepLabel, { num: 3 })}
            </span>
            <span
              className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${
                isStage3Active
                  ? 'text-indigo-700 bg-indigo-100 border-indigo-200'
                  : isStage3Done
                  ? 'text-emerald-700 bg-emerald-50 border-emerald-100'
                  : 'text-slate-500 bg-slate-100 border-slate-200'
              }`}
            >
              {isStage3Active
                ? t.stages.stage03.statusActive
                : isStage3Done
                ? t.stages.stage03.statusVerified
                : t.stages.stage03.statusPending}
            </span>
          </div>
          <div className="font-semibold text-xs text-slate-900 truncate mt-0.5">
            {t.stages.stage03.title}
          </div>
          <div className="text-[11px] text-slate-500 truncate">
            {t.stages.stage03.desc}
          </div>
        </div>
      </div>

      {/* Step 4: PR / Export Patch */}
      <div
        className={`p-3 rounded-xl border flex items-center gap-3 transition-all ${
          isStage4Done
            ? 'bg-white border-emerald-200 shadow-xs'
            : isStage4Active
            ? 'bg-amber-50/70 border-amber-300 shadow-xs'
            : 'bg-slate-50/60 border-slate-200 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 border ${
            isStage4Done
              ? 'bg-emerald-50 border-emerald-200 text-emerald-600'
              : isStage4Active
              ? 'bg-amber-100 border-amber-300 text-amber-700'
              : 'bg-slate-100 border-slate-200 text-slate-400'
          }`}
        >
          {isStage4Done ? (
            <GitPullRequest className="w-4 h-4 text-emerald-600" />
          ) : isStage4Active ? (
            <GitPullRequest className="w-4 h-4 text-amber-600" />
          ) : (
            <Clock className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              {format(t.stages.stepLabel, { num: 4 })}
            </span>
            <span
              className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${
                isStage4Done
                  ? 'text-emerald-700 bg-emerald-50 border-emerald-100'
                  : isStage4Active
                  ? 'text-amber-700 bg-amber-100 border-amber-200'
                  : 'text-slate-500 bg-slate-100 border-slate-200'
              }`}
            >
              {isStage4Done
                ? t.stages.stage04.statusDeployed
                : isStage4Active
                ? t.stages.stage04.statusReady
                : t.stages.stage04.statusLocked}
            </span>
          </div>
          <div className="font-semibold text-xs text-slate-900 truncate mt-0.5">
            {t.stages.stage04.title}
          </div>
          <div className="text-[11px] text-slate-500 truncate">
            {isStage4Done
              ? t.stages.stage04.descCreated
              : t.stages.stage04.descWaiting}
          </div>
        </div>
      </div>
    </div>
  );
};
