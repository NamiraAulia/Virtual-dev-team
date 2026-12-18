import React from 'react';
import {
  Terminal,
  FolderTree,
  FileCode,
  Search,
  Loader2,
} from 'lucide-react';
import type { TaskLogEntry } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface LiveActivityFeedProps {
  logs: TaskLogEntry[];
  isExploring: boolean;
  isLoading: boolean;
}

const toolIcons: Record<string, React.ReactNode> = {
  list_directory: <FolderTree className="w-3.5 h-3.5 text-light-primary" />,
  read_file: <FileCode className="w-3.5 h-3.5 text-success" />,
  search_code: <Search className="w-3.5 h-3.5 text-light-tertiary" />,
};

export const LiveActivityFeed: React.FC<LiveActivityFeedProps> = ({
  logs,
  isExploring,
  isLoading,
}) => {
  const { t, format } = useLanguage();

  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow overflow-hidden">
      {/* Header */}
      <div className="p-3.5 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low">
        <div className="flex items-center gap-2">
          <Terminal className="w-4 h-4 text-light-primary" />
          <h2 className="font-headline text-xs text-light-on-surface uppercase">
            {format(t.activityFeed.header, { count: logs.length })}
          </h2>
        </div>
        {isExploring && (
          <div className="flex items-center gap-1.5 text-light-on-primary bg-light-primary border border-light-outline-variant font-label text-[10px] px-2 py-0.5">
            <Loader2 className="w-3 h-3 animate-spin" />
            <span>{t.activityFeed.agentActiveBadge}</span>
          </div>
        )}
      </div>

      {/* Log Feed Body */}
      <div className="p-4 space-y-3 max-h-[500px] overflow-y-auto">
        {isLoading && logs.length === 0 ? (
          <div className="py-8 text-center text-xs text-light-on-surface-variant font-code">
            {t.activityFeed.loading}
          </div>
        ) : logs.length === 0 ? (
          <div className="py-8 text-center text-xs text-light-on-surface-variant font-code">
            {isExploring
              ? t.activityFeed.initializing
              : t.activityFeed.empty}
          </div>
        ) : (
          logs.map((log) => {
            const icon = toolIcons[log.tool_name] || (
              <Terminal className="w-3.5 h-3.5 text-light-on-surface-variant" />
            );

            return (
              <div
                key={log.id}
                className="bg-light-surface-container-low border border-light-outline-variant p-3 space-y-2 text-xs font-code"
              >
                {/* Step Header */}
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <div className="w-6 h-6 bg-light-surface-container-lowest border border-light-outline-variant flex items-center justify-center shrink-0">
                      {icon}
                    </div>
                    <span className="font-bold text-light-on-surface">
                      {t.common.step} #{log.step_number}:
                    </span>
                    <span className="font-bold text-light-on-secondary-container bg-light-secondary-container px-1.5 py-0.5 border border-light-outline-variant text-[11px] truncate">
                      {log.tool_name}
                    </span>
                  </div>

                  <span className="text-[10px] text-light-on-surface-variant shrink-0 tabular-nums">
                    {new Date(log.created_at).toLocaleTimeString()}
                  </span>
                </div>

                {/* Input Arguments */}
                <div className="bg-light-surface-container-lowest p-2 border border-light-outline-variant text-light-on-surface text-[11px] overflow-x-auto">
                  <span className="text-light-on-surface-variant select-none">{t.activityFeed.argsLabel} </span>
                  <code>{JSON.stringify(log.tool_input)}</code>
                </div>

                {/* Output Snippet */}
                {log.tool_output && (
                  <div className="bg-light-inverse-surface text-light-inverse-on-surface p-2.5 border border-light-outline-variant text-[10px] font-code leading-relaxed overflow-x-auto max-h-32">
                    <pre className="whitespace-pre-wrap">{log.tool_output}</pre>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
