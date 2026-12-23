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
      (status === 'approved' && !hasPatches) ||
      ((status === 'patch_ready' || hasPatches) &&
        !hasPr &&
        !isPostPr));
  const isStage3Done =
    !isTerminated && ((status === 'approved' && hasPatches) || isPostPr || hasPr);
  const isStage4Done = !isTerminated && (isPostPr || hasPr);
  const isStage4Active =
    !isTerminated &&
    (status === 'patch_ready' || (status === 'approved' && hasPatches)) &&
    !hasPr;

  return (
    <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
      {/* Step 1: Task Selected */}
      <div
        className={`p-3 border flex items-center gap-3 transition-colors ${
          isStage1Done
            ? 'bg-light-surface-container-lowest border-light-outline-variant pixel-shadow'
            : 'bg-light-surface-container border-light-outline-variant/60 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 border border-light-outline-variant flex items-center justify-center shrink-0 ${
            isStage1Done
              ? 'bg-success-container text-on-success-container'
              : 'bg-light-surface-container-high text-light-on-surface-variant'
          }`}
        >
          {isStage1Done ? (
            <CheckCircle2 className="w-4 h-4" />
          ) : (
            <ClipboardList className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="font-label text-[10px] text-light-on-surface-variant uppercase">
              {format(t.stages.stepLabel, { num: 1 })}
            </span>
            <span
              className={`font-label text-[10px] px-1.5 py-0.5 border border-light-outline-variant ${
                isStage1Done
                  ? 'bg-success-container text-on-success-container'
                  : 'bg-light-surface-container text-light-on-surface-variant'
              }`}
            >
              {isStage1Done ? t.stages.statusDone : t.stages.statusPending}
            </span>
          </div>
          <div className="font-title font-bold text-xs text-light-on-surface truncate mt-0.5">
            {t.stages.stage01.title}
          </div>
          <div className="text-[11px] text-light-on-surface-variant truncate">
            {isStage1Done ? t.stages.stage01.desc : t.stages.stage01.descEmpty}
          </div>
        </div>
      </div>

      {/* Step 2: Analysis & Plan */}
      <div
        className={`p-3 border flex items-center gap-3 transition-colors ${
          isStage2Active
            ? 'bg-light-secondary-container border-light-outline-variant pixel-shadow'
            : isTerminated
            ? 'bg-light-error-container border-light-error'
            : isStage2Done
            ? 'bg-light-surface-container-lowest border-light-outline-variant pixel-shadow'
            : 'bg-light-surface-container border-light-outline-variant/60 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 border border-light-outline-variant flex items-center justify-center shrink-0 ${
            isStage2Active
              ? 'bg-light-primary text-light-on-primary anim-pixel-blink'
              : isTerminated
              ? 'bg-light-error text-light-on-error'
              : isStage2Done
              ? 'bg-success-container text-on-success-container'
              : 'bg-light-surface-container-high text-light-on-surface-variant'
          }`}
        >
          {isTerminated ? (
            <XCircle className="w-4 h-4" />
          ) : isStage2Done ? (
            <CheckCircle2 className="w-4 h-4" />
          ) : (
            <Code2 className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="font-label text-[10px] text-light-on-surface-variant uppercase">
              {format(t.stages.stepLabel, { num: 2 })}
            </span>
            <span
              className={`font-label text-[10px] px-1.5 py-0.5 border border-light-outline-variant ${
                isStage2Active
                  ? 'bg-light-primary text-light-on-primary'
                  : isTerminated
                  ? 'bg-light-error text-light-on-error'
                  : isStage2Done
                  ? 'bg-success-container text-on-success-container'
                  : 'bg-light-surface-container text-light-on-surface-variant'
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
          <div className="font-title font-bold text-xs text-light-on-surface truncate mt-0.5">
            {t.stages.stage02.title}
          </div>
          <div className="text-[11px] text-light-on-surface-variant truncate">
            {t.stages.stage02.desc}
          </div>
        </div>
      </div>

      {/* Step 3: Patch & QA Review */}
      <div
        className={`p-3 border flex items-center gap-3 transition-colors ${
          isStage3Active
            ? 'bg-light-secondary-container border-light-outline-variant pixel-shadow'
            : isStage3Done
            ? 'bg-light-surface-container-lowest border-light-outline-variant pixel-shadow'
            : 'bg-light-surface-container border-light-outline-variant/60 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 border border-light-outline-variant flex items-center justify-center shrink-0 ${
            isStage3Active
              ? 'bg-light-primary text-light-on-primary'
              : isStage3Done
              ? 'bg-success-container text-on-success-container'
              : 'bg-light-surface-container-high text-light-on-surface-variant'
          }`}
        >
          {isStage3Done ? (
            <CheckCircle2 className="w-4 h-4" />
          ) : (
            <Search className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="font-label text-[10px] text-light-on-surface-variant uppercase">
              {format(t.stages.stepLabel, { num: 3 })}
            </span>
            <span
              className={`font-label text-[10px] px-1.5 py-0.5 border border-light-outline-variant ${
                isStage3Active
                  ? 'bg-light-primary text-light-on-primary'
                  : isStage3Done
                  ? 'bg-success-container text-on-success-container'
                  : 'bg-light-surface-container text-light-on-surface-variant'
              }`}
            >
              {isStage3Active
                ? t.stages.stage03.statusActive
                : isStage3Done
                ? t.stages.stage03.statusVerified
                : t.stages.stage03.statusPending}
            </span>
          </div>
          <div className="font-title font-bold text-xs text-light-on-surface truncate mt-0.5">
            {t.stages.stage03.title}
          </div>
          <div className="text-[11px] text-light-on-surface-variant truncate">
            {t.stages.stage03.desc}
          </div>
        </div>
      </div>

      {/* Step 4: PR / Export Patch */}
      <div
        className={`p-3 border flex items-center gap-3 transition-colors ${
          isStage4Done
            ? 'bg-light-surface-container-lowest border-light-outline-variant pixel-shadow'
            : isStage4Active
            ? 'bg-warning-container border-light-outline-variant pixel-shadow'
            : 'bg-light-surface-container border-light-outline-variant/60 opacity-75'
        }`}
      >
        <div
          className={`w-8 h-8 border border-light-outline-variant flex items-center justify-center shrink-0 ${
            isStage4Done
              ? 'bg-success-container text-on-success-container'
              : isStage4Active
              ? 'bg-warning text-on-warning'
              : 'bg-light-surface-container-high text-light-on-surface-variant'
          }`}
        >
          {isStage4Done ? (
            <GitPullRequest className="w-4 h-4" />
          ) : isStage4Active ? (
            <GitPullRequest className="w-4 h-4" />
          ) : (
            <Clock className="w-4 h-4" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="font-label text-[10px] text-light-on-surface-variant uppercase">
              {format(t.stages.stepLabel, { num: 4 })}
            </span>
            <span
              className={`font-label text-[10px] px-1.5 py-0.5 border border-light-outline-variant ${
                isStage4Done
                  ? 'bg-success-container text-on-success-container'
                  : isStage4Active
                  ? 'bg-warning text-on-warning'
                  : 'bg-light-surface-container text-light-on-surface-variant'
              }`}
            >
              {isStage4Done
                ? t.stages.stage04.statusDeployed
                : isStage4Active
                ? t.stages.stage04.statusReady
                : t.stages.stage04.statusLocked}
            </span>
          </div>
          <div className="font-title font-bold text-xs text-light-on-surface truncate mt-0.5">
            {t.stages.stage04.title}
          </div>
          <div className="text-[11px] text-light-on-surface-variant truncate">
            {isStage4Done
              ? t.stages.stage04.descCreated
              : t.stages.stage04.descWaiting}
          </div>
        </div>
      </div>
    </div>
  );
};
