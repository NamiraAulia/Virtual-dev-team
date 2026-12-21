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
  HeartPulse,
} from "lucide-react";
import { useLanguage } from "../context/LanguageContext";
import type { Project, ProjectAutonomyLevel, ProjectCreateInput } from "../types";
import { AVAILABLE_MODELS } from "../constants/models";

export type SidebarTab = "dashboard" | "health" | "office" | "team" | "logs" | "prs";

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
      id: "health" as const,
      label: t.sidebar.codeHealth,
      icon: HeartPulse,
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
          className="fixed inset-0 z-30 bg-light-scrim/50 lg:hidden"
          onClick={onMobileClose}
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-light-surface-container-lowest border-r-2 border-light-outline-variant flex flex-col justify-between shrink-0 h-screen text-light-on-surface transition-transform duration-200 lg:sticky lg:top-0 lg:translate-x-0 ${
          isMobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Brand & Navigation */}
        <div className="overflow-y-auto flex-1">
          <div className="p-4 border-b-2 border-light-outline-variant flex items-center justify-between gap-2 bg-light-surface-container-low">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-9 h-9 bg-light-primary text-light-on-primary border border-light-outline-variant pixel-shadow flex items-center justify-center shrink-0">
                <Sparkles className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <div className="font-headline text-title-md text-light-on-surface leading-tight truncate">
                  {t.header.brandName}
                </div>
                <div className="font-body text-[11px] text-light-on-surface-variant truncate">
                  {t.sidebar.engineSubtitle}
                </div>
              </div>
            </div>
            {onMobileClose && (
              <button
                type="button"
                onClick={onMobileClose}
                className="lg:hidden p-1.5 border border-light-outline-variant text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container transition-colors cursor-pointer"
                title={t.sidebar.closeMenuTooltip}
                aria-label={t.sidebar.closeMenuTooltip}
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Project Workspace Isolation Switcher */}
          {onProjectChange && (
            <div className="p-3 border-b border-light-outline-variant bg-light-surface-container-low space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-label text-[10px] uppercase text-light-on-surface-variant flex items-center gap-1.5">
                  <FolderGit2 className="w-3 h-3 text-light-primary" />
                  {t.sidebar.projectWorkspace}
                </span>
                {onCreateProject && (
                  <button
                    type="button"
                    onClick={() => setShowAddProject((prev) => !prev)}
                    className="font-label text-[10px] text-light-primary hover:underline cursor-pointer flex items-center gap-0.5"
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
                  className="w-full appearance-none bg-light-surface-container-lowest border border-light-outline-variant px-2.5 py-1.5 pr-7 font-code text-[11px] text-light-on-surface focus:outline-none focus:border-light-primary cursor-pointer"
                >
                  <option value="">{t.sidebar.allProjects}</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.repo_full_name})
                    </option>
                  ))}
                </select>
                <ChevronDown className="w-3.5 h-3.5 text-light-on-surface-variant absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              </div>

              {activeProject && (
                <div className="space-y-1.5 pt-1">
                  <div className="flex items-center justify-between text-[10px] font-code text-light-on-surface-variant">
                    <span>{t.sidebar.tokenBudgetLabel}</span>
                    <span className="tabular-nums">
                      {activeProject.tokens_used_today}/{activeProject.daily_token_limit}
                    </span>
                  </div>
                  <div className="w-full h-2 bg-light-surface-container-high border border-light-outline-variant overflow-hidden">
                    <div
                      className={`h-full transition-all ${
                        tokenPercent >= 90 ? "bg-light-error" : "bg-light-primary"
                      }`}
                      style={{ width: `${tokenPercent}%` }}
                    />
                  </div>
                  {onUpdateProjectAutonomy && (
                    <div className="pt-1 space-y-1">
                      <div className="font-label text-[10px] text-light-on-surface-variant">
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
                        className="w-full bg-light-surface-container-lowest border border-light-outline-variant px-2 py-1 font-code text-[10px] text-light-primary focus:outline-none focus:border-light-primary cursor-pointer disabled:opacity-50"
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
                        type="button"
                        onClick={() => onScanProject(activeProject.id, false)}
                        disabled={isScanningProject}
                        className="flex-1 inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 bg-light-surface-container-lowest hover:bg-light-surface-container border border-light-outline-variant text-light-primary font-label text-[10px] transition-colors cursor-pointer disabled:opacity-50"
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
                        type="button"
                        onClick={() => onScanProject(activeProject.id, true)}
                        disabled={isScanningProject}
                        title={t.sidebar.forceRescanTooltip}
                        className="px-2 py-1.5 bg-light-surface-container hover:bg-light-surface-container-high border border-light-outline-variant text-light-on-surface font-code text-[10px] font-bold transition-colors cursor-pointer disabled:opacity-50 shrink-0"
                      >
                        {t.sidebar.forceRescanBtn}
                      </button>
                    </div>
                  )}
                </div>
              )}

              {showAddProject && onCreateProject && (
                <form
                  onSubmit={handleCreateSubmit}
                  className="space-y-1.5 pt-2 bg-light-surface-container-lowest p-2.5 border border-light-outline-variant pixel-shadow"
                >
                  <input
                    type="text"
                    value={newProjName}
                    onChange={(e) => setNewProjName(e.target.value)}
                    placeholder={t.sidebar.projectNamePlaceholder}
                    className="w-full px-2 py-1 text-[11px] bg-light-surface-container-low border border-light-outline-variant text-light-on-surface focus:outline-none focus:border-light-primary"
                  />
                  <input
                    type="text"
                    value={newProjRepo}
                    onChange={(e) => {
                      setNewProjRepo(e.target.value);
                      if (projError) setProjError(null);
                    }}
                    placeholder={t.sidebar.repoPlaceholder}
                    className="w-full px-2 py-1 text-[11px] font-code bg-light-surface-container-low border border-light-outline-variant text-light-on-surface focus:outline-none focus:border-light-primary"
                  />
                  <select
                    value={newProjAutonomy}
                    onChange={(e) => setNewProjAutonomy(e.target.value as ProjectAutonomyLevel)}
                    className="w-full px-2 py-1 text-[10px] font-code bg-light-surface-container-low border border-light-outline-variant text-light-on-surface focus:outline-none focus:border-light-primary"
                  >
                    <option value="analysis_only">{t.sidebar.policyAnalysisOnly}</option>
                    <option value="pr_only">{t.sidebar.policyPrOnly}</option>
                    <option value="auto_merge">{t.sidebar.policyAutoMerge}</option>
                  </select>
                  {projError && (
                    <p className="text-[10px] text-light-error font-code leading-tight">
                      {projError}
                    </p>
                  )}
                  <button
                    type="submit"
                    disabled={isCreatingProj || !newProjName.trim() || !newProjRepo.includes("/")}
                    className="w-full py-1.5 bg-light-primary hover:bg-light-primary-container text-light-on-primary border border-light-outline-variant font-label text-[10px] cursor-pointer disabled:opacity-50"
                  >
                    {t.common.save}
                  </button>
                </form>
              )}
            </div>
          )}

          {/* Navigation Menu */}
          <nav className="p-3 space-y-1.5" aria-label="Main Navigation">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = currentTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    onTabChange(item.id);
                    if (onMobileClose) onMobileClose();
                  }}
                  className={`w-full flex items-center gap-2.5 px-3 py-2.5 font-label text-[11px] transition-colors cursor-pointer border ${
                    isActive
                      ? "bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant pixel-shadow"
                      : "bg-transparent border-transparent text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface hover:border-light-outline-variant"
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 shrink-0 ${
                      isActive ? "text-light-primary" : "text-light-on-surface-variant"
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Runtime Status & Model Selector */}
        <div className="p-3 border-t-2 border-light-outline-variant bg-light-surface-container">
          <div className="p-3 border border-light-outline-variant bg-light-surface-container-lowest space-y-2.5">
            {/* Connection Status */}
            <div className="flex items-center justify-between">
              <span className="font-label text-[10px] uppercase text-light-on-surface-variant">
                {t.sidebar.runtime}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 border border-light-outline-variant font-label text-[10px] ${
                  isBackendConnected
                    ? "bg-success-container text-on-success-container"
                    : "bg-light-error-container text-light-on-error-container"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 ${
                    isBackendConnected ? "bg-success anim-pixel-blink" : "bg-light-error"
                  }`}
                />
                {isBackendConnected ? t.common.online : t.common.offline}
              </span>
            </div>

            {/* AI Model Dropdown */}
            <div className="space-y-1">
              <div className="font-label text-[10px] text-light-on-surface-variant flex items-center gap-1.5">
                <Cpu className="w-3 h-3 text-light-primary shrink-0" />
                <span>{t.sidebar.aiEngineLabel}</span>
              </div>
              <div className="relative">
                <select
                  value={selectedModel}
                  onChange={(e) => onModelChange(e.target.value)}
                  className="w-full bg-light-surface-container-low text-light-on-surface font-code text-[11px] px-2.5 py-1.5 pr-7 border border-light-outline-variant focus:outline-none focus:border-light-primary appearance-none cursor-pointer"
                  title={t.sidebar.selectModelTooltip}
                >
                  {AVAILABLE_MODELS.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({m.quotaTag})
                    </option>
                  ))}
                </select>
                <ChevronDown className="w-3.5 h-3.5 text-light-on-surface-variant absolute right-2 top-2 pointer-events-none" />
              </div>
            </div>

            {/* Autonomy Badge */}
            <div className="text-[10px] text-light-on-surface-variant flex items-center gap-1.5 font-code pt-1.5 border-t border-light-outline-variant">
              <ShieldCheck className="w-3.5 h-3.5 text-light-primary shrink-0" />
              <span className="truncate">{t.sidebar.guardedAutonomy}</span>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
};
