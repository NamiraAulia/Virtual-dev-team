import React from 'react';
import { CheckCircle, RotateCw, FileCode } from 'lucide-react';
import type { TaskLogEntry } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface LiveTurnBannerProps {
  status: string | undefined;
  logs: TaskLogEntry[];
  isExploring: boolean;
}

export const LiveTurnBanner: React.FC<LiveTurnBannerProps> = ({
  status,
  logs,
  isExploring,
}) => {
  const { t, format } = useLanguage();
  const currentStep = logs.length > 0 ? logs.length : 1;
  const maxSteps = 5;
  const lastLog = logs.length > 0 ? logs[logs.length - 1] : null;

  // Derive counts
  const fileCount = logs.filter((l) => l.tool_name === 'read_file').length || (isExploring ? 1 : 4);
  const searchCount = logs.filter((l) => l.tool_name === 'search_code' || l.tool_name === 'list_directory').length || (isExploring ? 1 : 2);

  // Format running command description
  let runningDesc = t.telemetryBanner.initializedDesc;
  if (isExploring) {
    if (lastLog) {
      const argsStr = JSON.stringify(lastLog.tool_input).replace(/[{}"]/g, '');
      runningDesc = `${lastLog.tool_name}(${argsStr})`;
    } else {
      runningDesc = t.telemetryBanner.exploringTreeDesc;
    }
  } else if (
    status === 'patch_ready' ||
    status === 'approved' ||
    status === 'pr_created' ||
    status === 'merged_deploying' ||
    status === 'healed_verified'
  ) {
    runningDesc = t.telemetryBanner.synthesizedDesc;
  } else if (status === 'failed' || status === 'rejected' || status === 'auto_rolled_back') {
    runningDesc = t.telemetryBanner.haltedDesc;
  }

  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow px-4 py-3 flex flex-col md:flex-row md:items-center justify-between gap-3">
      {/* Left: Turn Badge & Running Tool Status */}
      <div className="flex items-start md:items-center gap-3 min-w-0 flex-1">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-warning-container border border-light-outline-variant text-on-warning-container font-label text-[11px] shrink-0">
          <span className="w-2 h-2 bg-warning anim-pixel-blink" />
          {t.common.turn} {Math.min(currentStep, maxSteps)} / {maxSteps}
        </div>

        <div className="flex items-center gap-2 min-w-0 flex-1">
          {isExploring ? (
            <RotateCw className="w-4 h-4 text-light-primary animate-spin shrink-0" />
          ) : (
            <FileCode className="w-4 h-4 text-light-on-surface-variant shrink-0" />
          )}

          <div className="text-xs font-code bg-light-surface-container-low border border-light-outline-variant px-3 py-1.5 text-light-on-surface truncate w-full flex items-center gap-2">
            <span className="text-light-on-surface-variant font-semibold select-none">
              {isExploring ? t.telemetryBanner.runningPrefix : t.telemetryBanner.statusPrefix}
            </span>
            <span className="text-light-on-surface font-medium truncate">
              {runningDesc}
            </span>
          </div>
        </div>
      </div>

      {/* Right: Quick Telemetry Invariants & Elapsed Bar */}
      <div className="flex items-center gap-2 text-xs font-code shrink-0 justify-end border-t md:border-t-0 pt-2 md:pt-0 border-light-outline-variant">
        <div className="flex items-center gap-1.5 text-on-success-container bg-success-container px-2.5 py-1 border border-light-outline-variant">
          <CheckCircle className="w-3.5 h-3.5 text-success" />
          <span>{format(t.telemetryBanner.readFiles, { count: fileCount })}</span>
        </div>

        <div className="flex items-center gap-1.5 text-light-on-secondary-container bg-light-secondary-container px-2.5 py-1 border border-light-outline-variant">
          <span className="w-1.5 h-1.5 bg-light-primary" />
          <span>{format(t.telemetryBanner.astInvariants, { count: searchCount })}</span>
        </div>
      </div>
    </div>
  );
};
