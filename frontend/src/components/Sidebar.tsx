import React, { useState } from "react";
import {
  LayoutDashboard,
  Users,
  Activity,
  GitPullRequest,
  ShieldCheck,
  Cpu,
  Sparkles,
  ChevronDown,
  Building2,
  FolderGit2,
  Radar,
  Plus,
  Loader2,
  X,
} from "lucide-react";
import { useLanguage } from "../context/LanguageContext";
import type { Project, ProjectAutonomyLevel, ProjectCreateInput } from "../types";

export type SidebarTab = "dashboard" | "office" | "team" | "logs" | "prs";

interface SidebarProps {
  currentTab: SidebarTab;
  onTabChange: (tab: SidebarTab) => void;
  isBackendConnected: boolean;
  selectedModel?: string;
  onModelChange: (modelId: string) => void;
  projects?: Project[];
  selectedProjectId?: string | null;
  onProjectChange?: (projectId: string | null) => void;
  onScanProject?: (projectId: string, force?: boolean) => void;
  isScanningProject?: boolean;
  onCreateProject?: (payload: ProjectCreateInput) => Promise<void>;
  onUpdateProjectAutonomy?: (projectId: string, autonomyLevel: ProjectAutonomyLevel) => void;
  isUpdatingProjectAutonomy?: boolean;
  isMobileOpen?: boolean;
  onMobileClose?: () => void;
}

import { AVAILABLE_MODELS } from "../constants/models";

export const Sidebar: React.FC<SidebarProps> = ({
  currentTab,
  onTabChange,
  isBackendConnected,
  selectedModel = "gemini-flash-latest",
  onModelChange,
  projects = [],
  selectedProjectId = null,
  onProjectChange,
  onScanProject,
  isScanningProject = false,
  onCreateProject,
  onUpdateProjectAutonomy,
  isUpdatingProjectAutonomy = false,
  isMobileOpen = false,
  onMobileClose,
}) => {
  const { t } = useLanguage();
  const [showAddProject, setShowAddProject] = useState(false);
  const [newProjName, setNewProjName] = useState("");
  const [newProjRepo, setNewProjRepo] = useState("");
  const [newProjAutonomy, setNewProjAutonomy] = useState<ProjectAutonomyLevel>("pr_only");
  const [isCreatingProj, setIsCreatingProj] = useState(false);
  const [projError, setProjError] = useState<string | null>(null);

  const normalizeRepoFullName = (raw: string): string => {
    let cleaned = raw.trim();
    for (const prefix of ["https://github.com/", "http://github.com/", "github.com/"]) {
      if (cleaned.toLowerCase().startsWith(prefix)) {
        cleaned = cleaned.slice(prefix.length);
        break;
      }
    }
    cleaned = cleaned.replace(/^\/+|\/+$/g, "");
    if (cleaned.endsWith(".git")) {
      cleaned = cleaned.slice(0, -4);
    }
    const parts = cleaned.split("/").filter(Boolean);
    return parts.length >= 2 ? `${parts[0]}/${parts[1]}` : cleaned;
  };

  const activeProject = projects.find((p) => p.id === selectedProjectId) || null;
  const tokenPercent = activeProject
    ? Math.min(100, Math.round((activeProject.tokens_used_today / Math.max(1, activeProject.daily_token_limit)) * 100))
    : 0;

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const normalizedRepo = normalizeRepoFullName(newProjRepo);
    if (!onCreateProject || !newProjName.trim() || !/^[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/.test(normalizedRepo)) {
      setProjError(t.sidebar.errInvalidRepo);
      return;
    }
    setProjError(null);
    setIsCreatingProj(true);
    try {
      await onCreateProject({
        name: newProjName.trim(),
        repo_full_name: normalizedRepo,
        autonomy_level: newProjAutonomy,
      });
      setNewProjName("");
      setNewProjRepo("");
      setNewProjAutonomy("pr_only");
      setShowAddProject(false);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : t.sidebar.errSaveProject;
      setProjError(msg);
    } finally {
      setIsCreatingProj(false);
    }
  };

  const navItems = [
    {
      id: "dashboard" as const,
      label: t.sidebar.commandBoard,
      icon: LayoutDashboard,
    },
    {
      id: "office" as const,
      label: t.sidebar.office2d,
      icon: Building2,
    },
    {
      id: "team" as const,
      label: (t.sidebar as Record<string, string>).aiTeam || "Tim & Rapat AI",
      icon: Users,
    },
    {
      id: "logs" as const,
      label: t.sidebar.auditLogs,
      icon: Activity,
    },
    {
      id: "prs" as const,
      label: t.sidebar.prHistory,
      icon: GitPullRequest,
    },
  ];

  return (
    <>
      {isMobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/60 backdrop-blur-xs lg:hidden"
          onClick={onMobileClose}
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-slate-900 border-r border-slate-800 flex flex-col justify-between shrink-0 h-screen text-slate-200 transition-transform duration-200 lg:sticky lg:top-0 lg:translate-x-0 ${
          isMobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
      {/* Brand & Navigation */}
      <div className="overflow-y-auto">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-500 flex items-center justify-center text-white shadow-md shadow-indigo-900/40 shrink-0">
              <Sparkles className="w-4.5 h-4.5 text-indigo-100" />
            </div>
            <div className="min-w-0">
              <div className="font-bold text-sm text-white tracking-tight flex items-center gap-1.5 truncate">
                {t.header.brandName}
              </div>
              <div className="text-[11px] font-mono text-slate-400 font-medium truncate">
                {t.sidebar.engineSubtitle}
              </div>
            </div>
          </div>
          {onMobileClose && (
            <button
              type="button"
              onClick={onMobileClose}
              className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors cursor-pointer"
              title={t.sidebar.closeMenuTooltip}
              aria-label={t.sidebar.closeMenuTooltip}
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Project Workspace Isolation Switcher */}
        {onProjectChange && (
          <div className="p-3 border-b border-slate-800/80 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <FolderGit2 className="w-3 h-3 text-indigo-400" />
                {t.sidebar.projectWorkspace}
              </span>
              {onCreateProject && (
                <button
                  onClick={() => setShowAddProject((prev) => !prev)}
                  className="text-[10px] font-mono font-semibold text-indigo-400 hover:text-indigo-300 cursor-pointer flex items-center gap-0.5"
                >
                  <Plus className="w-3 h-3" />
                  <span>{t.sidebar.addProjectBtn.replace("+ ", "")}</span>
                </button>
              )}
            </div>

            <div className="relative">
              <select
                value={selectedProjectId || ""}
                onChange={(e) => onProjectChange(e.target.value || null)}
                className="w-full appearance-none bg-slate-950 border border-slate-800 hover:border-slate-700 rounded-lg px-2.5 py-1.5 pr-7 text-[11px] font-mono text-slate-200 focus:outline-none focus:border-indigo-500 cursor-pointer"
              >
                <option value="">{t.sidebar.allProjects}</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.repo_full_name})
                  </option>
                ))}
              </select>
              <ChevronDown className="w-3.5 h-3.5 text-slate-500 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
            </div>

            {activeProject && (
              <div className="space-y-1.5 pt-0.5">
                <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                  <span>{t.sidebar.tokenBudgetLabel}</span>
                  <span>
                    {activeProject.tokens_used_today}/{activeProject.daily_token_limit}
                  </span>
                </div>
                <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all ${
                      tokenPercent >= 90 ? "bg-rose-500" : "bg-indigo-500"
                    }`}
                    style={{ width: `${tokenPercent}%` }}
                  />
                </div>
                {onUpdateProjectAutonomy && (
                  <div className="pt-1 space-y-1">
                    <div className="text-[10px] font-mono text-slate-400">
                      {t.sidebar.autonomyPolicyLabel}
                    </div>
                    <select
                      value={activeProject.autonomy_level || "pr_only"}
                      disabled={isUpdatingProjectAutonomy}
                      onChange={(e) =>
                        onUpdateProjectAutonomy(
                          activeProject.id,
                          e.target.value as ProjectAutonomyLevel
                        )
                      }
                      className="w-full bg-slate-950 border border-slate-800 hover:border-slate-700 rounded-lg px-2 py-1 text-[10px] font-mono text-emerald-300 focus:outline-none focus:border-indigo-500 cursor-pointer disabled:opacity-50"
                    >
                      <option value="analysis_only">{t.sidebar.policyAnalysisOnly}</option>
                      <option value="pr_only">{t.sidebar.policyPrOnly}</option>
                      <option value="auto_merge">{t.sidebar.policyAutoMerge}</option>
                    </select>
                  </div>
                )}
                {onScanProject && (
                  <div className="flex items-center gap-1.5 mt-1">
                    <button
                      onClick={() => onScanProject(activeProject.id, false)}
                      disabled={isScanningProject}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/30 border border-indigo-500/40 text-indigo-300 text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-50"
                    >
                      {isScanningProject ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Radar className="w-3.5 h-3.5" />
                      )}
                      <span>
                        {isScanningProject ? t.sidebar.scanningRepoBtn : t.sidebar.scanRepoBtn}
                      </span>
                    </button>
                    <button
                      onClick={() => onScanProject(activeProject.id, true)}
                      disabled={isScanningProject}
                      title={t.sidebar.forceRescanTooltip}
                      className="px-2 py-1.5 rounded-lg bg-slate-800/80 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10px] font-mono font-semibold transition-colors cursor-pointer disabled:opacity-50 shrink-0"
                    >
                      {t.sidebar.forceRescanBtn}
                    </button>
                  </div>
                )}
              </div>
            )}

            {showAddProject && onCreateProject && (
              <form onSubmit={handleCreateSubmit} className="space-y-1.5 pt-1 bg-slate-950/70 p-2 rounded-lg border border-slate-800">
                <input
                  type="text"
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder={t.sidebar.projectNamePlaceholder}
                  className="w-full px-2 py-1 text-[11px] bg-slate-900 border border-slate-700 rounded text-slate-200 focus:outline-none focus:border-indigo-500"
                />
                <input
                  type="text"
                  value={newProjRepo}
                  onChange={(e) => {
                    setNewProjRepo(e.target.value);
                    if (projError) setProjError(null);
                  }}
                  placeholder={t.sidebar.repoPlaceholder}
                  className="w-full px-2 py-1 text-[11px] bg-slate-900 border border-slate-700 rounded text-slate-200 focus:outline-none focus:border-indigo-500"
                />
                <select
                  value={newProjAutonomy}
                  onChange={(e) => setNewProjAutonomy(e.target.value as ProjectAutonomyLevel)}
                  className="w-full px-2 py-1 text-[10px] font-mono bg-slate-900 border border-slate-700 rounded text-slate-200 focus:outline-none focus:border-indigo-500"
                >
                  <option value="analysis_only">{t.sidebar.policyAnalysisOnly}</option>
                  <option value="pr_only">{t.sidebar.policyPrOnly}</option>
                  <option value="auto_merge">{t.sidebar.policyAutoMerge}</option>
                </select>
                {projError && (
                  <p className="text-[10px] text-rose-400 font-mono leading-tight">
                    {projError}
                  </p>
                )}
                <button
                  type="submit"
                  disabled={isCreatingProj || !newProjName.trim() || !newProjRepo.includes("/")}
                  className="w-full py-1 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-semibold cursor-pointer disabled:opacity-50"
                >
                  {t.common.save}
                </button>
              </form>
            )}
          </div>
        )}

        {/* Navigation Menu */}
        <nav className="p-3 space-y-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = currentTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  onTabChange(item.id);
                  if (onMobileClose) onMobileClose();
                }}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold transition-all duration-150 cursor-pointer ${
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40 shadow-sm"
                    : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-200"
                }`}
              >
                <Icon
                  className={`w-4 h-4 transition-colors ${
                    isActive ? "text-indigo-400" : "text-slate-500"
                  }`}
                />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Runtime Status & Model Selector */}
      <div className="p-3 border-t border-slate-800/80 bg-slate-950/40">
        <div className="p-3 rounded-xl border border-slate-800 bg-slate-900/80 space-y-2.5">
          {/* Connection Status */}
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-400">
              {t.sidebar.runtime}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold border ${
                isBackendConnected
                  ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                  : "bg-rose-500/10 text-rose-400 border-rose-500/30"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  isBackendConnected
                    ? "bg-emerald-400 animate-pulse"
                    : "bg-rose-400"
                }`}
              />
              {isBackendConnected ? t.common.online : t.common.offline}
            </span>
          </div>

          {/* AI Model Dropdown */}
          <div className="space-y-1">
            <div className="text-[10px] font-mono text-slate-400 flex items-center gap-1.5">
              <Cpu className="w-3 h-3 text-indigo-400 shrink-0" />
              <span>{t.sidebar.aiEngineLabel}</span>
            </div>
            <div className="relative">
              <select
                value={selectedModel}
                onChange={(e) => onModelChange(e.target.value)}
                className="w-full bg-slate-800/90 text-slate-200 font-medium text-xs px-2.5 py-1.5 pr-7 rounded-lg border border-slate-700/80 focus:outline-none focus:border-indigo-500 appearance-none cursor-pointer"
                title={t.sidebar.selectModelTooltip}
              >
                {AVAILABLE_MODELS.map((m) => (
                  <option key={m.id} value={m.id} className="bg-slate-900 text-slate-200">
                    {m.name} ({m.quotaTag})
                  </option>
                ))}
              </select>
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 absolute right-2 top-2.5 pointer-events-none" />
            </div>
          </div>

          {/* Autonomy Badge */}
          <div className="text-[10px] text-slate-400 flex items-center gap-1.5 font-mono pt-1.5 border-t border-slate-800">
            <ShieldCheck className="w-3.5 h-3.5 text-indigo-400" />
            <span>{t.sidebar.guardedAutonomy}</span>
          </div>
        </div>
      </div>
    </aside>
    </>
  );
};

