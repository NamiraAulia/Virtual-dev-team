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
    bg: 'bg-amber-50',
    text: 'text-amber-700',
    border: 'border-amber-200',
    icon: <Sparkles className="w-3 h-3 text-amber-600" />,
  },
  pending: {
    bg: 'bg-slate-100',
    text: 'text-slate-700',
    border: 'border-slate-200',
    icon: <Clock className="w-3 h-3 text-slate-500" />,
  },
  exploring: {
    bg: 'bg-indigo-50',
    text: 'text-indigo-700',
    border: 'border-indigo-200',
    icon: <RotateCw className="w-3 h-3 text-indigo-600 animate-spin" />,
  },
  plan_ready: {
    bg: 'bg-blue-50',
    text: 'text-blue-700',
    border: 'border-blue-200',
    icon: <FileText className="w-3 h-3 text-blue-600" />,
  },
  analysis_completed: {
    bg: 'bg-teal-50',
    text: 'text-teal-700',
    border: 'border-teal-200',
    icon: <CheckCircle2 className="w-3 h-3 text-teal-600" />,
  },
  patch_ready: {
    bg: 'bg-emerald-50',
    text: 'text-emerald-700',
    border: 'border-emerald-200',
    icon: <CheckCircle2 className="w-3 h-3 text-emerald-600" />,
  },
  approved: {
    bg: 'bg-emerald-50',
    text: 'text-emerald-700',
    border: 'border-emerald-200',
    icon: <CheckCircle2 className="w-3 h-3 text-emerald-600" />,
  },
  pr_created: {
    bg: 'bg-emerald-50',
    text: 'text-emerald-700',
    border: 'border-emerald-200',
    icon: <CheckCircle2 className="w-3 h-3 text-emerald-600" />,
  },
  merged_deploying: {
    bg: 'bg-cyan-50',
    text: 'text-cyan-700',
    border: 'border-cyan-200',
    icon: <RotateCw className="w-3 h-3 text-cyan-600 animate-spin" />,
  },
  healed_verified: {
    bg: 'bg-emerald-100',
    text: 'text-emerald-800',
    border: 'border-emerald-300',
    icon: <CheckCircle2 className="w-3 h-3 text-emerald-700" />,
  },
  auto_rolled_back: {
    bg: 'bg-orange-50',
    text: 'text-orange-700',
    border: 'border-orange-200',
    icon: <AlertCircle className="w-3 h-3 text-orange-600" />,
  },
  rejected: {
    bg: 'bg-rose-50',
    text: 'text-rose-700',
    border: 'border-rose-200',
    icon: <XCircle className="w-3 h-3 text-rose-600" />,
  },
  failed: {
    bg: 'bg-rose-50',
    text: 'text-rose-700',
    border: 'border-rose-200',
    icon: <AlertCircle className="w-3 h-3 text-rose-600" />,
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
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
      {/* Header */}
      <div className="p-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-bold text-slate-800 uppercase tracking-wider font-mono">
            {format(t.taskList.queueTitle, { count: visibleTasks.length })}
          </h2>
        </div>
        <button
          onClick={onNewTaskClick}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-indigo-600 text-white hover:bg-indigo-700 transition-colors shadow-xs cursor-pointer"
          title={t.taskList.createTaskTooltip}
        >
          <Plus className="w-3.5 h-3.5" />
          <span>{t.header.newTaskButton.replace('+ ', '')}</span>
        </button>
      </div>

      {/* Filter Tabs: All vs AI Proposed */}
      <div className="px-3 py-2 border-b border-slate-100 bg-slate-50/40 flex items-center gap-1.5">
        <button
          onClick={() => setFilterMode('all')}
          className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
            filterMode === 'all'
              ? 'bg-slate-800 text-white'
              : 'text-slate-600 hover:bg-slate-200/70'
          }`}
        >
          {format(t.taskList.allFilter, { count: tasks.length })}
        </button>
        <button
          onClick={() => setFilterMode('proposed')}
          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
            filterMode === 'proposed'
              ? 'bg-amber-600 text-white'
              : 'text-amber-700 bg-amber-50 hover:bg-amber-100 border border-amber-200'
          }`}
        >
          <Sparkles className="w-3 h-3" />
          <span>{format(t.taskList.proposedFilter, { count: proposedCount })}</span>
        </button>
      </div>

      {/* Task Items */}
      <div className="divide-y divide-slate-100 max-h-[360px] overflow-y-auto">
        {isLoading && tasks.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400 font-mono">
            {t.taskList.loading}
          </div>
        ) : visibleTasks.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400 font-mono">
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
                className={`p-3 cursor-pointer transition-all ${
                  isSelected
                    ? 'bg-indigo-50/70 border-l-3 border-indigo-600'
                    : 'hover:bg-slate-50'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex-1 flex flex-col gap-1">
                    {isSentry && (
                      <span className="inline-flex items-center gap-1 text-[9px] font-mono font-bold text-rose-700 bg-rose-50 border border-rose-200 px-1.5 py-0.5 rounded w-max">
                        <span className="w-1.5 h-1.5 rounded-full bg-rose-600 animate-pulse" />
                        ⚡ SENTRY ALERT
                      </span>
                    )}
                    <span className="text-xs font-bold text-slate-900 line-clamp-1">
                      {task.title}
                    </span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold border shrink-0 ${config.bg} ${config.text} ${config.border}`}
                  >
                    {config.icon}
                    {label}
                  </span>
                </div>

                <div className="flex items-center justify-between mt-2 gap-2 text-[10px] font-mono text-slate-500">
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 truncate max-w-[180px]" title={task.repo_full_name}>
                    <FolderGit2 className="w-3 h-3 text-indigo-500 shrink-0" />
                    <span className="truncate">{task.repo_full_name}</span>
                  </span>
                  <span className="shrink-0">{new Date(task.created_at).toLocaleTimeString()}</span>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
