import React from 'react';
import {
  Clock,
  CheckCircle2,
  XCircle,
  RotateCw,
  AlertCircle,
  Plus,
  FileText,
  Sparkles,
  FolderGit2,
} from 'lucide-react';
import type { Task, TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface TaskListProps {
  tasks: Task[];
  selectedTaskId: string | null;
  onSelectTask: (taskId: string) => void;
  onNewTaskClick: () => void;
  isLoading: boolean;
}

const statusConfig: Record<
  TaskStatus,
  { bg: string; text: string; border: string; icon: React.ReactNode }
> = {
  proposed: {
    bg: 'bg-warning-container',
    text: 'text-on-warning-container',
    border: 'border-light-outline-variant',
    icon: <Sparkles className="w-3 h-3 text-warning" />,
  },
  pending: {
    bg: 'bg-light-surface-container',
    text: 'text-light-on-surface-variant',
    border: 'border-light-outline-variant',
    icon: <Clock className="w-3 h-3 text-light-on-surface-variant" />,
  },
  exploring: {
    bg: 'bg-light-secondary-container',
    text: 'text-light-on-secondary-container',
    border: 'border-light-outline-variant',
    icon: <RotateCw className="w-3 h-3 text-light-primary animate-spin" />,
  },
  plan_ready: {
    bg: 'bg-light-secondary-container',
    text: 'text-light-on-secondary-container',
    border: 'border-light-outline-variant',
    icon: <FileText className="w-3 h-3 text-light-primary" />,
  },
  analysis_completed: {
    bg: 'bg-success-container',
    text: 'text-on-success-container',
    border: 'border-light-outline-variant',
    icon: <CheckCircle2 className="w-3 h-3 text-success" />,
  },
  patch_ready: {
    bg: 'bg-success-container',
    text: 'text-on-success-container',
    border: 'border-light-outline-variant',
    icon: <CheckCircle2 className="w-3 h-3 text-success" />,
  },
  needs_review: {
    bg: 'bg-amber-50',
    text: 'text-amber-800',
    border: 'border-amber-200',
    icon: <AlertCircle className="w-3 h-3 text-amber-600" />,
  },
  approved: {
    bg: 'bg-success-container',
    text: 'text-on-success-container',
    border: 'border-light-outline-variant',
    icon: <CheckCircle2 className="w-3 h-3 text-success" />,
  },
  pr_created: {
    bg: 'bg-success-container',
    text: 'text-on-success-container',
    border: 'border-light-outline-variant',
    icon: <CheckCircle2 className="w-3 h-3 text-success" />,
  },
  merged_deploying: {
    bg: 'bg-light-secondary-container',
    text: 'text-light-on-secondary-container',
    border: 'border-light-outline-variant',
    icon: <RotateCw className="w-3 h-3 text-light-primary animate-spin" />,
  },
  healed_verified: {
    bg: 'bg-success-container',
    text: 'text-on-success-container',
    border: 'border-light-outline-variant',
    icon: <CheckCircle2 className="w-3 h-3 text-success" />,
  },
  auto_rolled_back: {
    bg: 'bg-warning-container',
    text: 'text-on-warning-container',
    border: 'border-light-outline-variant',
    icon: <AlertCircle className="w-3 h-3 text-warning" />,
  },
  rejected: {
    bg: 'bg-light-error-container',
    text: 'text-light-on-error-container',
    border: 'border-light-error',
    icon: <XCircle className="w-3 h-3 text-light-error" />,
  },
  failed: {
    bg: 'bg-light-error-container',
    text: 'text-light-on-error-container',
    border: 'border-light-error',
    icon: <AlertCircle className="w-3 h-3 text-light-error" />,
  },
};

export const TaskList: React.FC<TaskListProps> = ({
  tasks,
  selectedTaskId,
  onSelectTask,
  onNewTaskClick,
  isLoading,
}) => {
  const { t, format } = useLanguage();
  const [filterMode, setFilterMode] = React.useState<'all' | 'proposed'>('all');

  const proposedCount = tasks.filter((item) => item.status === 'proposed').length;
  const visibleTasks =
    filterMode === 'proposed'
      ? tasks.filter((item) => item.status === 'proposed')
      : tasks;

  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow overflow-hidden">
      {/* Header */}
      <div className="p-3.5 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low">
        <div className="flex items-center gap-2">
          <h2 className="font-headline text-xs text-light-on-surface uppercase">
            {format(t.taskList.queueTitle, { count: visibleTasks.length })}
          </h2>
        </div>
        <button
          type="button"
          onClick={onNewTaskClick}
          className="inline-flex items-center gap-1 px-2.5 py-1 font-label text-[10px] bg-light-primary text-light-on-primary border border-light-outline-variant hover:bg-light-primary-container transition-colors cursor-pointer"
          title={t.taskList.createTaskTooltip}
        >
          <Plus className="w-3 h-3" />
          <span>{t.header.newTaskButton.replace('+ ', '')}</span>
        </button>
      </div>

      {/* Filter Tabs: All vs AI Proposed */}
      <div className="px-3 py-2 border-b border-light-outline-variant bg-light-surface-container flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setFilterMode('all')}
          className={`px-2.5 py-1 font-label text-[10px] border transition-colors cursor-pointer ${
            filterMode === 'all'
              ? 'bg-light-inverse-surface text-light-inverse-on-surface border-light-outline-variant'
              : 'bg-light-surface-container-lowest text-light-on-surface-variant border-light-outline-variant hover:bg-light-surface-container-low'
          }`}
        >
          {format(t.taskList.allFilter, { count: tasks.length })}
        </button>
        <button
          type="button"
          onClick={() => setFilterMode('proposed')}
          className={`inline-flex items-center gap-1 px-2.5 py-1 font-label text-[10px] border transition-colors cursor-pointer ${
            filterMode === 'proposed'
              ? 'bg-warning text-on-warning border-light-outline-variant'
              : 'bg-warning-container text-on-warning-container border-light-outline-variant hover:bg-light-surface-container-lowest'
          }`}
        >
          <Sparkles className="w-3 h-3" />
          <span>{format(t.taskList.proposedFilter, { count: proposedCount })}</span>
        </button>
      </div>

      {/* Task Items */}
      <div className="divide-y divide-light-outline-variant/40 max-h-[360px] overflow-y-auto">
        {isLoading && tasks.length === 0 ? (
          <div className="p-6 text-center text-xs text-light-on-surface-variant font-code">
            {t.taskList.loading}
          </div>
        ) : visibleTasks.length === 0 ? (
          <div className="p-6 text-center text-xs text-light-on-surface-variant font-code">
            {t.taskList.empty}
          </div>
        ) : (
          visibleTasks.map((task) => {
            const isSelected = task.id === selectedTaskId;
            const config = statusConfig[task.status] || statusConfig.pending;
            const label = t.taskList.statuses[task.status] || task.status;
            const isSentry =
              task.description.toLowerCase().includes('sentry') ||
              task.title.toLowerCase().includes('sentry') ||
              task.title.startsWith('TypeError:') ||
              task.title.startsWith('Unhandled');

            return (
              <div
                key={task.id}
                onClick={() => onSelectTask(task.id)}
                className={`p-3 cursor-pointer transition-colors ${
                  isSelected
                    ? 'bg-light-secondary-container border-l-4 border-l-light-primary'
                    : 'hover:bg-light-surface-container-low'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex-1 flex flex-col gap-1 min-w-0">
                    {isSentry && (
                      <span className="inline-flex items-center gap-1 font-label text-[9px] text-light-on-error-container bg-light-error-container border border-light-error px-1.5 py-0.5 w-max">
                        <span className="w-1.5 h-1.5 bg-light-error anim-pixel-blink" />
                        SENTRY ALERT
                      </span>
                    )}
                    <span className="font-title font-bold text-xs text-light-on-surface line-clamp-1">
                      {task.title}
                    </span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-1.5 py-0.5 font-label text-[9px] border shrink-0 ${config.bg} ${config.text} ${config.border}`}
                  >
                    {config.icon}
                    {label}
                  </span>
                </div>

                <div className="flex items-center justify-between mt-2 gap-2 text-[10px] font-code text-light-on-surface-variant">
                  <span
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 bg-light-surface-container border border-light-outline-variant text-light-on-surface truncate max-w-[180px]"
                    title={task.repo_full_name}
                  >
                    <FolderGit2 className="w-3 h-3 text-light-primary shrink-0" />
                    <span className="truncate">{task.repo_full_name}</span>
                  </span>
                  <span className="shrink-0 tabular-nums">
                    {new Date(task.created_at).toLocaleTimeString()}
                  </span>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
