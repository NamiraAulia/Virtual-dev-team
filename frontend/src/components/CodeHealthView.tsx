import React, { useState } from "react";
import {
  HeartPulse,
  RefreshCw,
  FileCode2,
  AlertTriangle,
  Sparkles,
  CheckCircle2,
  Wrench,
} from "lucide-react";
import { useLanguage } from "../context/LanguageContext";
import type { CodeHealthReport, Project, StaticSignal } from "../types";

interface CodeHealthViewProps {
  project: Project | null;
  report: CodeHealthReport | null;
  isLoading: boolean;
  isCreatingTask: boolean;
  onRefreshHealth: () => void;
  onCreateRefactorTask: (issue: StaticSignal) => void;
}

const SEVERITY_BADGE: Record<StaticSignal["severity"], string> = {
  critical: "bg-light-error-container text-light-on-error-container border-light-error",
  high: "bg-light-error-container text-light-on-error-container border-light-error",
  medium: "bg-warning-container text-on-warning-container border-warning",
  low: "bg-light-surface-container text-light-on-surface-variant border-light-outline-variant",
};

const GRADE_STYLE: Record<string, string> = {
  A: "bg-success-container text-on-success-container border-success",
  B: "bg-success-container text-on-success-container border-success",
  C: "bg-warning-container text-on-warning-container border-warning",
  D: "bg-light-error-container text-light-on-error-container border-light-error",
  F: "bg-light-error-container text-light-on-error-container border-light-error",
};

export const CodeHealthView: React.FC<CodeHealthViewProps> = ({
  project,
  report,
  isLoading,
  isCreatingTask,
  onRefreshHealth,
  onCreateRefactorTask,
}) => {
  const { t } = useLanguage();
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [createdKeys, setCreatedKeys] = useState<Record<string, boolean>>({});

  if (!project) {
    return (
      <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-8 text-center pixel-shadow">
        <HeartPulse className="w-8 h-8 text-light-primary mx-auto mb-3" />
        <p className="font-label text-xs text-light-on-surface">
          {t.codeHealth.selectProjectHint}
        </p>
      </div>
    );
  }

  const categories = report ? Object.keys(report.issue_counts) : [];
  const filteredIssues =
    report?.issues.filter(
      (issue) => selectedCategory === "all" || issue.category === selectedCategory,
    ) || [];

  const handleCreateTask = (issue: StaticSignal) => {
    const key = `${issue.file_path}:${issue.line_number}:${issue.category}`;
    setCreatedKeys((prev) => ({ ...prev, [key]: true }));
    onCreateRefactorTask(issue);
  };

  return (
    <div className="space-y-5">
      {/* Header Bar */}
      <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <HeartPulse className="w-5 h-5 text-light-primary" />
            <h2 className="font-label text-sm uppercase tracking-wider text-light-on-surface">
              {t.codeHealth.title}
            </h2>
            <span className="px-2 py-0.5 bg-success-container text-on-success-container border border-light-outline-variant font-code text-[10px]">
              $0 Token Static Analysis
            </span>
          </div>
          <p className="font-code text-xs text-light-on-surface-variant mt-1">
            {project.name} ({project.repo_full_name})
          </p>
        </div>

        <button
          type="button"
          onClick={onRefreshHealth}
          disabled={isLoading}
          className="inline-flex items-center gap-2 px-3.5 py-2 bg-light-primary hover:bg-light-primary-container text-light-on-primary border border-light-outline-variant font-label text-[11px] pixel-shadow cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>{isLoading ? t.codeHealth.analyzingBtn : t.codeHealth.analyzeBtn}</span>
        </button>
      </div>

      {!report ? (
        <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-10 text-center pixel-shadow space-y-3">
          <Sparkles className="w-8 h-8 text-light-primary mx-auto" />
          <p className="font-label text-xs text-light-on-surface">
            {t.codeHealth.emptyTitle}
          </p>
          <p className="font-code text-xs text-light-on-surface-variant max-w-md mx-auto">
            {t.codeHealth.emptyDesc}
          </p>
        </div>
      ) : (
        <>
          {/* Summary Metrics */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow flex items-center justify-between">
              <div>
                <p className="font-label text-[10px] uppercase text-light-on-surface-variant">
                  {t.codeHealth.scoreLabel}
                </p>
                <p className="font-code text-2xl font-bold text-light-on-surface mt-1">
                  {report.health_score}
                  <span className="text-xs text-light-on-surface-variant">/100</span>
                </p>
              </div>
              <span
                className={`w-10 h-10 flex items-center justify-center border-2 font-label text-base ${
                  GRADE_STYLE[report.grade] || GRADE_STYLE.C
                }`}
              >
                {report.grade}
              </span>
            </div>

            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow">
              <p className="font-label text-[10px] uppercase text-light-on-surface-variant">
                {t.codeHealth.filesLabel}
              </p>
              <p className="font-code text-2xl font-bold text-light-on-surface mt-1">
                {report.files_analyzed}
              </p>
            </div>

            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow">
              <p className="font-label text-[10px] uppercase text-light-on-surface-variant">
                {t.codeHealth.functionsLabel}
              </p>
              <p className="font-code text-2xl font-bold text-light-on-surface mt-1">
                {report.total_functions}
              </p>
            </div>

            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow">
              <p className="font-label text-[10px] uppercase text-light-on-surface-variant">
                {t.codeHealth.locLabel}
              </p>
              <p className="font-code text-2xl font-bold text-light-on-surface mt-1">
                {report.total_loc.toLocaleString()}
              </p>
            </div>

            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow">
              <p className="font-label text-[10px] uppercase text-light-on-surface-variant">
                {t.codeHealth.issuesLabel}
              </p>
              <p className="font-code text-2xl font-bold text-light-on-surface mt-1">
                {report.issues.length}
              </p>
            </div>
          </div>

          {/* Category Filter Chips */}
          {categories.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setSelectedCategory("all")}
                className={`px-2.5 py-1 border font-code text-[11px] cursor-pointer ${
                  selectedCategory === "all"
                    ? "bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant font-bold"
                    : "bg-light-surface-container-lowest text-light-on-surface-variant border-light-outline-variant"
                }`}
              >
                {t.codeHealth.allFilter} ({report.issues.length})
              </button>
              {categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setSelectedCategory(cat)}
                  className={`px-2.5 py-1 border font-code text-[11px] cursor-pointer ${
                    selectedCategory === cat
                      ? "bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant font-bold"
                      : "bg-light-surface-container-lowest text-light-on-surface-variant border-light-outline-variant"
                  }`}
                >
                  {cat} ({report.issue_counts[cat]})
                </button>
              ))}
            </div>
          )}

          {/* Issues List */}
          {filteredIssues.length === 0 ? (
            <div className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-6 text-center pixel-shadow">
              <CheckCircle2 className="w-6 h-6 text-success mx-auto mb-2" />
              <p className="font-code text-xs text-light-on-surface">
                {t.codeHealth.noIssuesText}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {filteredIssues.map((issue, idx) => {
                const key = `${issue.file_path}:${issue.line_number}:${issue.category}`;
                const alreadyCreated = !!createdKeys[key];
                return (
                  <div
                    key={`${key}-${idx}`}
                    className="bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow space-y-2.5"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`px-1.5 py-0.5 border font-code text-[10px] uppercase font-bold ${
                              SEVERITY_BADGE[issue.severity]
                            }`}
                          >
                            {issue.severity}
                          </span>
                          <span className="px-1.5 py-0.5 bg-light-surface-container border border-light-outline-variant font-code text-[10px] text-light-primary">
                            {issue.category}
                          </span>
                          <span className="inline-flex items-center gap-1 font-code text-[11px] text-light-on-surface-variant">
                            <FileCode2 className="w-3.5 h-3.5" />
                            {issue.file_path}:{issue.line_number}
                          </span>
                        </div>
                        <p className="font-body text-xs text-light-on-surface flex items-center gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5 text-warning shrink-0" />
                          <span>{issue.message}</span>
                        </p>
                      </div>

                      <button
                        type="button"
                        disabled={isCreatingTask || alreadyCreated}
                        onClick={() => handleCreateTask(issue)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-light-surface-container hover:bg-light-secondary-container border border-light-outline-variant font-label text-[10px] text-light-primary cursor-pointer disabled:opacity-50 shrink-0"
                      >
                        <Wrench className="w-3 h-3" />
                        <span>
                          {alreadyCreated
                            ? t.codeHealth.taskCreatedBtn
                            : t.codeHealth.createTaskBtn}
                        </span>
                      </button>
                    </div>

                    {issue.snippet && (
                      <pre className="p-2.5 bg-light-surface-container-low border border-light-outline-variant font-code text-[11px] text-light-on-surface overflow-x-auto leading-relaxed">
                        {issue.snippet}
                      </pre>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
};
