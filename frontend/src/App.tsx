import { useState, useEffect, lazy, Suspense } from "react";
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitPullRequest, ExternalLink, Plus, ChevronDown, ChevronUp, Trash2, MonitorPlay } from "lucide-react";
import { api } from "./api/client";
import type { Task, StandardPlan, Project } from "./types";
import { usePersistentState } from "./hooks/usePersistentState";
import { useTaskStream } from "./hooks/useTaskStream";
import { useDashboardMutations } from "./hooks/useDashboardMutations";
import { Sidebar } from "./components/Sidebar";
import { Header } from "./components/Header";
import { PipelineStages } from "./components/PipelineStages";
import { LiveTurnBanner } from "./components/LiveTurnBanner";
import { RCAPanel } from "./components/RCAPanel";
import { DiffViewer } from "./components/DiffViewer";
import { ActionControls } from "./components/ActionControls";
import { TaskList } from "./components/TaskList";
import { LiveActivityFeed } from "./components/LiveActivityFeed";
import { PlanViewer } from "./components/PlanViewer";
import { TeamDiscussion } from "./components/TeamDiscussion";
import { MiniOffice2D } from "./components/MiniOffice2D";
import { CodeHealthView } from "./components/CodeHealthView";
import type { BusinessLogicReport, CodeHealthReport } from "./types";

const TaskModal = lazy(() =>
  import("./components/TaskModal").then((m) => ({ default: m.TaskModal })),
);
const SentryModal = lazy(() =>
  import("./components/SentryModal").then((m) => ({ default: m.SentryModal })),
);
const MorningDigestModal = lazy(() =>
  import("./components/MorningDigestModal").then((m) => ({
    default: m.MorningDigestModal,
  })),
);
const KPIModal = lazy(() =>
  import("./components/KPIModal").then((m) => ({ default: m.KPIModal })),
);
const Office2DFullPage = lazy(() =>
  import("./components/Office2DFullPage").then((m) => ({
    default: m.Office2DFullPage,
  })),
);
import type { SidebarTab } from "./components/Sidebar";
import { LoginGate } from "./components/LoginGate";
import { AuthProvider } from "./context/AuthContext";
import { LanguageProvider, useLanguage } from "./context/LanguageContext";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function DashboardContent() {
  const qc = useQueryClient();
  const { language, t, format } = useLanguage();
  const [selectedTaskId, setSelectedTaskId] = usePersistentState(
    "virtual_dev_team_selected_task",
    null,
  );
  const [selectedModelRaw, setSelectedModel] = usePersistentState(
    "patchops_ai_model",
    "gemini-flash-latest",
  );
  const selectedModel = selectedModelRaw || "gemini-flash-latest";

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSentryModalOpen, setIsSentryModalOpen] = useState(false);
  const [isMorningDigestOpen, setIsMorningDigestOpen] = useState(false);
  const [isKPIOpen, setIsKPIOpen] = useState(false);
  const [isMiniOfficeExpanded, setIsMiniOfficeExpanded] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [isBackendConnected, setIsBackendConnected] = useState(true);
  const [currentTab, setCurrentTab] = useState<SidebarTab>("dashboard");

  const [selectedProjectId, setSelectedProjectIdState] = usePersistentState(
    "virtual_dev_team_selected_project",
    null,
  );

  const setSelectedProjectId = (projectId: string | null) => {
    setSelectedProjectIdState(projectId);
    setSelectedTaskId(null);
  };

  const { data: projects = [], isSuccess: isProjectsSuccess } = useQuery<
    Project[]
  >({
    queryKey: ["projects"],
    queryFn: api.getProjects,
  });

  const effectiveProjectId =
    isProjectsSuccess &&
    selectedProjectId &&
    !projects.some((p) => p.id === selectedProjectId)
      ? null
      : selectedProjectId;

  const activeProject =
    projects.find((p) => p.id === effectiveProjectId) || null;

  const { data: tasks = [], isLoading: isTasksLoading } = useQuery<Task[]>({
    queryKey: ["tasks", effectiveProjectId],
    queryFn: () => api.getTasks(effectiveProjectId),
  });

  const {
    data: codeHealthReport = null,
    isFetching: isHealthLoading,
    refetch: refetchCodeHealth,
  } = useQuery<CodeHealthReport | null>({
    queryKey: ["project_health", effectiveProjectId],
    queryFn: async () => {
      if (!effectiveProjectId) return null;
      const res = await api.getProjectHealth(effectiveProjectId);
      qc.invalidateQueries({ queryKey: ["projects"] });
      return res;
    },
    enabled: false,
    staleTime: Infinity,
    gcTime: 1000 * 60 * 30,
  });

  const {
    data: businessLogicReport = null,
    isFetching: isExtractingLogic,
    refetch: refetchBusinessLogic,
  } = useQuery<BusinessLogicReport | null>({
    queryKey: ["project_business_logic", effectiveProjectId, language],
    queryFn: async () => {
      if (!effectiveProjectId) return null;
      const res = await api.extractBusinessLogic(effectiveProjectId, language);
      qc.invalidateQueries({ queryKey: ["projects"] });
      return res;
    },
    enabled: false,
    staleTime: Infinity,
    gcTime: 1000 * 60 * 30,
  });

  const localLogicMutation = useMutation({
    mutationFn: ({
      files,
      repoName,
    }: {
      files: Record<string, string>;
      repoName?: string;
    }) => {
      if (!effectiveProjectId) {
        return Promise.reject(new Error("No active project"));
      }
      return api.extractLocalBusinessLogic(effectiveProjectId, files, repoName, language);
    },
    onSuccess: (data) => {
      qc.setQueryData(["project_business_logic", effectiveProjectId, language], data);
      qc.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const effectiveCodeHealth =
    codeHealthReport ?? activeProject?.last_health_report ?? null;
  const effectiveBusinessLogic =
    businessLogicReport ?? activeProject?.last_business_logic ?? null;

  const effectiveTaskId =
    (selectedTaskId && tasks.some((t) => t.id === selectedTaskId)
      ? selectedTaskId
      : null) || (tasks.length > 0 ? tasks[0].id : "");

  // 2. Health check
  useEffect(() => {
    const check = async () => {
      try {
        await api.checkHealth();
        setIsBackendConnected(true);
      } catch {
        setIsBackendConnected(false);
      }
    };
    check();
    const interval = setInterval(check, 15000);
    return () => clearInterval(interval);
  }, []);

  // Keyboard shortcut Ctrl+N / Cmd+N
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") {
        e.preventDefault();
        setIsModalOpen(true);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  // 3. Fetch active task detail & patches (SSE primary + lightweight polling fallback while active)
  const { data: taskDetail } = useQuery({
    queryKey: ["task", effectiveTaskId],
    queryFn: () => (effectiveTaskId ? api.getTask(effectiveTaskId) : null),
    enabled: !!effectiveTaskId,
    refetchInterval: (query) => {
      const st = query.state.data?.task?.status;
      return st === "exploring" || st === "approved" ? 4000 : false;
    },
  });

  const activeTask =
    taskDetail?.task ||
    tasks.find((t) => t.id === effectiveTaskId) ||
    (tasks.length > 0 ? tasks[0] : undefined);
  const activePatches = taskDetail?.patches || [];
  const isExploring = activeTask?.status === "exploring";
  const isStreaming = isExploring || activeTask?.status === "approved";

  const { data: taskLogs = [], isLoading: isLogsLoading } = useQuery({
    queryKey: ["task_logs", effectiveTaskId],
    queryFn: () => (effectiveTaskId ? api.getTaskLogs(effectiveTaskId) : []),
    enabled: !!effectiveTaskId,
    refetchInterval: isStreaming ? 4000 : false,
  });

  const { data: planData, isLoading: isPlanLoading } = useQuery({
    queryKey: ["plan", effectiveTaskId],
    queryFn: () => (effectiveTaskId ? api.getPlan(effectiveTaskId) : null),
    enabled: !!effectiveTaskId,
  });

  const activePlan: StandardPlan | null | undefined =
    planData && typeof planData === "object" && "plan" in planData
      ? (planData as { plan?: StandardPlan | null }).plan
      : (planData as StandardPlan | null | undefined);

  // Real-time Server-Sent Events (SSE) Stream
  useTaskStream(effectiveTaskId, isStreaming);

  // Centralized Mutations
  const {
    createMutation,
    runMutation,
    resetMutation,
    deleteMutation,
    approveMutation,
    rejectMutation,
    verifyPatchesMutation,
    generatePlanMutation,
    decidePlanMutation,
    scanProjectMutation,
    createProjectMutation,
    updateProjectMutation,
    approveProposedMutation,
    rejectProposedMutation,
  } = useDashboardMutations({
    projects,
    effectiveProjectId,
    selectedProjectId,
    selectedTaskId,
    effectiveTaskId,
    language,
    selectedModel,
    setSelectedTaskId,
    setSelectedProjectId,
  });

  const activeRepo =
    activeTask?.repo_full_name.split("/")[1] ||
    activeTask?.repo_full_name ||
    "gopos-app";

  return (
    <div className="min-h-screen bg-light-surface flex text-light-on-surface font-body">
      <Sidebar
        currentTab={currentTab}
        onTabChange={setCurrentTab}
        isBackendConnected={isBackendConnected}
        selectedModel={selectedModel}
        onModelChange={setSelectedModel}
        projects={projects}
        selectedProjectId={selectedProjectId}
        onProjectChange={setSelectedProjectId}
        onScanProject={(pid, force = false) => scanProjectMutation.mutate({ projectId: pid, force })}
        isScanningProject={scanProjectMutation.isPending}
        onCreateProject={async (payload) => {
          await createProjectMutation.mutateAsync(payload);
        }}
        onUpdateProjectAutonomy={(projectId, autonomyLevel) =>
          updateProjectMutation.mutate({ projectId, autonomy_level: autonomyLevel })
        }
        isUpdatingProjectAutonomy={updateProjectMutation.isPending}
        isMobileOpen={isMobileSidebarOpen}
        onMobileClose={() => setIsMobileSidebarOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <Header
          onNewTaskClick={() => setIsModalOpen(true)}
          onSentryClick={() => setIsSentryModalOpen(true)}
          onMorningDigestClick={() => setIsMorningDigestOpen(true)}
          onKPIClick={() => setIsKPIOpen(true)}
          onMenuClick={() => setIsMobileSidebarOpen(true)}
          isBackendConnected={isBackendConnected}
          activeRepo={activeRepo}
        />

        <main className="flex-1 p-6 space-y-5 overflow-y-auto">
          {currentTab === "dashboard" && (
            <div className="space-y-5">
              <PipelineStages
                status={activeTask?.status}
                hasPatches={activePatches.length > 0}
                hasPr={!!activeTask?.pr_number}
              />

              <LiveTurnBanner
                status={activeTask?.status}
                logs={taskLogs}
                isExploring={isExploring}
              />

              {/* Collapsible Mini Office 2D (collapsed by default to keep workspace above the fold) */}
              <div className="space-y-2">
                <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow px-4 py-2.5 flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <MonitorPlay className="w-4 h-4 text-light-primary shrink-0" />
                    <span className="font-headline text-xs text-light-on-surface">
                      {t.miniOffice.title}
                    </span>
                    <span className="hidden sm:inline text-xs text-light-on-surface-variant truncate">
                      — {t.commandBoard.miniOfficeHint}
                    </span>
                    {isExploring && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 bg-success-container text-on-success-container border border-light-outline-variant font-label text-[10px]">
                        <span className="w-1.5 h-1.5 bg-success anim-pixel-blink" />
                        Live
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setIsMiniOfficeExpanded((prev) => !prev)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 bg-light-surface-container-low hover:bg-light-surface-container border border-light-outline-variant font-label text-[11px] text-light-on-surface cursor-pointer transition-colors"
                    >
                      <span>
                        {isMiniOfficeExpanded
                          ? t.commandBoard.hideMiniOffice
                          : t.commandBoard.showMiniOffice}
                      </span>
                      {isMiniOfficeExpanded ? (
                        <ChevronUp className="w-3.5 h-3.5 text-light-on-surface-variant" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-light-on-surface-variant" />
                      )}
                    </button>
                  </div>
                </div>

                {isMiniOfficeExpanded && (
                  <MiniOffice2D
                    status={activeTask?.status}
                    logs={taskLogs}
                    isExploring={isExploring}
                    onOpenFullOffice={() => setCurrentTab("office")}
                  />
                )}
              </div>

              <div className="flex items-center justify-between gap-2 bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow px-4 py-2 text-xs font-code">
                <div className="flex items-center gap-2 overflow-x-auto max-w-full">
                  <span className="text-light-on-surface-variant font-label uppercase text-[10px] shrink-0">
                    {t.commandBoard.activeTaskLabel}
                  </span>
                  {tasks.length === 0 ? (
                    <span className="text-light-on-surface-variant text-xs font-body italic">
                      {t.commandBoard.noActiveTasks}
                    </span>
                  ) : (
                    tasks.map((taskItem) => (
                      <button
                        key={taskItem.id}
                        type="button"
                        onClick={() => setSelectedTaskId(taskItem.id)}
                        className={`px-2.5 py-1 text-xs font-code truncate max-w-[200px] cursor-pointer text-left transition-colors shrink-0 border ${
                          taskItem.id === effectiveTaskId
                            ? "bg-light-secondary-container text-light-on-secondary-container font-bold border-light-outline-variant"
                            : "text-light-on-surface-variant hover:bg-light-surface-container-low border-transparent"
                        }`}
                        title={taskItem.title}
                      >
                        {taskItem.title}
                      </button>
                    ))
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0 pl-3 border-l border-light-outline-variant">
                  {activeTask && (
                    <button
                      type="button"
                      onClick={() => {
                        if (
                          window.confirm(
                            format(t.commandBoard.confirmDeleteTask, {
                              title: activeTask.title,
                            }),
                          )
                        ) {
                          deleteMutation.mutate(activeTask.id);
                        }
                      }}
                      disabled={deleteMutation.isPending}
                      className="p-1.5 text-light-on-surface-variant hover:text-light-error hover:bg-light-error-container border border-transparent hover:border-light-error transition-colors cursor-pointer disabled:opacity-50"
                      title={t.commandBoard.deleteActiveTaskTitle}
                      aria-label={t.commandBoard.deleteActiveTaskTitle}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => setIsModalOpen(true)}
                    className="flex items-center gap-1 text-light-primary hover:underline font-label text-[11px] cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>{t.commandBoard.newButton}</span>
                  </button>
                </div>
              </div>

              {/* Standard Plan 7-Elemen & Decision Gate (AI Proposes, Human Decides) */}
              <PlanViewer
                plan={activePlan}
                task={activeTask}
                isLoading={isPlanLoading}
                onGeneratePlan={() =>
                  activeTask && generatePlanMutation.mutate(activeTask.id)
                }
                onDecide={(decision, selectedOption, notes) =>
                  activeTask &&
                  decidePlanMutation.mutate({
                    taskId: activeTask.id,
                    decision,
                    selectedOption,
                    notes,
                  })
                }
                onApproveProposed={() =>
                  activeTask && approveProposedMutation.mutate(activeTask.id)
                }
                onRejectProposed={() =>
                  activeTask &&
                  rejectProposedMutation.mutate({ taskId: activeTask.id })
                }
                isProposedActionLoading={
                  approveProposedMutation.isPending ||
                  rejectProposedMutation.isPending
                }
                isDecideLoading={decidePlanMutation.isPending}
                isGenerateLoading={generatePlanMutation.isPending}
              />

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-5 space-y-4">
                  <RCAPanel
                    task={activeTask}
                    patches={activePatches}
                    logs={taskLogs}
                    onNewTaskClick={() => setIsModalOpen(true)}
                  />
                </div>

                <div className="lg:col-span-7 space-y-4">
                  <DiffViewer
                    patches={activePatches}
                    taskTitle={activeTask?.title}
                  />

                  <ActionControls
                    task={activeTask}
                    patches={activePatches}
                    plan={activePlan}
                    onRun={() =>
                      activeTask &&
                      runMutation.mutate({
                        taskId: activeTask.id,
                        language,
                        model: selectedModel,
                      })
                    }
                    onApprove={(comment) =>
                      activeTask &&
                      approveMutation.mutate({
                        taskId: activeTask.id,
                        comment,
                        language,
                      })
                    }
                    onReject={(reason) =>
                      activeTask &&
                      rejectMutation.mutate({ taskId: activeTask.id, reason })
                    }
                    onReset={() =>
                      activeTask && resetMutation.mutate(activeTask.id)
                    }
                    onVerifyPatches={() =>
                      activeTask &&
                      verifyPatchesMutation.mutate({
                        taskId: activeTask.id,
                        language,
                      })
                    }
                    isVerifyLoading={verifyPatchesMutation.isPending}
                    onApproveProposed={() =>
                      activeTask &&
                      approveProposedMutation.mutate(activeTask.id)
                    }
                    onRejectProposed={(reason) =>
                      activeTask &&
                      rejectProposedMutation.mutate({
                        taskId: activeTask.id,
                        reason,
                      })
                    }
                    isProposedActionLoading={
                      approveProposedMutation.isPending ||
                      rejectProposedMutation.isPending
                    }
                    isRunLoading={runMutation.isPending}
                    isApproveLoading={approveMutation.isPending}
                    isRejectLoading={rejectMutation.isPending}
                    isResetLoading={resetMutation.isPending}
                  />
                </div>
              </div>
            </div>
          )}

          {currentTab === "health" && (
            <CodeHealthView
              project={activeProject}
              report={effectiveCodeHealth}
              businessLogic={effectiveBusinessLogic}
              existingTasks={tasks}
              isLoading={isHealthLoading}
              isExtractingLogic={isExtractingLogic || localLogicMutation.isPending}
              isCreatingTask={createMutation.isPending}
              onRefreshHealth={() => refetchCodeHealth()}
              onExtractBusinessLogic={() => refetchBusinessLogic()}
              onExtractLocalBusinessLogic={(files, repoName) =>
                localLogicMutation.mutate({ files, repoName })
              }
              onCreateRefactorTask={(issue) => {
                if (!activeProject) return;
                createMutation.mutate(
                  {
                    data: {
                      title: `[HEALTH] Refactor ${issue.category} in ${issue.file_path}`,
                      description: `${issue.message}\n\n**File:** \`${issue.file_path}:${issue.line_number}\`\n**Category:** ${issue.category}\n**Severity:** ${issue.severity}\n\n\`\`\`\n${issue.snippet}\n\`\`\``,
                      repo_full_name: activeProject.repo_full_name,
                      project_id: activeProject.id,
                      execution_mode: "plan_then_patch",
                      analysis_type: "bug_rca",
                    },
                    autoRun: false,
                  },
                  {
                    onSuccess: () => {
                      setCurrentTab("dashboard");
                    },
                  },
                );
              }}
              onCreateTaskFromLogic={(logic) => {
                if (!activeProject) return;
                createMutation.mutate(
                  {
                    data: {
                      title: `[LOGIC] Review & Improve Business Logic (${logic.project_type})`,
                      description: logic.markdown.slice(0, 6000),
                      repo_full_name: activeProject.repo_full_name,
                      project_id: activeProject.id,
                      execution_mode: "plan_then_patch",
                      analysis_type: "feature_analysis",
                    },
                    autoRun: false,
                  },
                  {
                    onSuccess: () => {
                      setCurrentTab("dashboard");
                    },
                  },
                );
              }}
            />
          )}

          {currentTab === "office" && (
            <Suspense
              fallback={
                <div className="p-8 text-center text-xs text-slate-500">
                  {t.common.loading}
                </div>
              }
            >
              <Office2DFullPage
                activeTask={activeTask}
                logs={taskLogs}
                isExploring={isExploring}
                onGoToDashboard={() => setCurrentTab("dashboard")}
              />
            </Suspense>
          )}

          {currentTab === "team" && (
            <div className="space-y-5">
              <TeamDiscussion
                key={activeTask?.id || "none"}
                task={activeTask}
              />
            </div>
          )}

          {currentTab === "logs" && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <div className="lg:col-span-1">
                <TaskList
                  tasks={tasks}
                  selectedTaskId={selectedTaskId}
                  onSelectTask={setSelectedTaskId}
                  onNewTaskClick={() => setIsModalOpen(true)}
                  isLoading={isTasksLoading}
                />
              </div>
              <div className="lg:col-span-2">
                <LiveActivityFeed
                  logs={taskLogs}
                  isExploring={isExploring}
                  isLoading={isLogsLoading}
                />
              </div>
            </div>
          )}

          {/* Tab 3: PR & Patch History */}
          {currentTab === "prs" && (
            <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-light-outline-variant pb-3">
                <div className="flex items-center gap-2">
                  <GitPullRequest className="w-5 h-5 text-light-primary" />
                  <h2 className="font-headline text-sm text-light-on-surface">
                    {t.commandBoard.prSectionTitle}
                  </h2>
                </div>
              </div>

              <div className="divide-y divide-light-outline-variant/40">
                {tasks.filter(
                  (taskItem) =>
                    taskItem.status === "approved" ||
                    taskItem.status === "pr_created" ||
                    taskItem.status === "merged_deploying" ||
                    taskItem.status === "healed_verified" ||
                    taskItem.status === "auto_rolled_back" ||
                    taskItem.pr_number,
                ).length === 0 ? (
                  <div className="py-8 text-center text-xs text-light-on-surface-variant font-code">
                    {t.commandBoard.noApprovedPrs}
                  </div>
                ) : (
                  tasks
                    .filter(
                      (taskItem) =>
                        taskItem.status === "approved" ||
                        taskItem.status === "pr_created" ||
                        taskItem.status === "merged_deploying" ||
                        taskItem.status === "healed_verified" ||
                        taskItem.status === "auto_rolled_back" ||
                        taskItem.pr_number,
                    )
                    .map((taskItem) => (
                      <div
                        key={taskItem.id}
                        className="py-3 flex items-center justify-between flex-wrap gap-2 text-xs font-code"
                      >
                        <div>
                          <div className="font-title font-bold text-light-on-surface">
                            {taskItem.title}
                          </div>
                          <div className="text-[11px] text-light-on-surface-variant">
                            {taskItem.repo_full_name} •{" "}
                            {taskItem.pr_number
                              ? `PR #${taskItem.pr_number}`
                              : t.commandBoard.patchOnlyLabel}
                          </div>
                        </div>

                        {taskItem.pr_url && (
                          <a
                            href={taskItem.pr_url}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center gap-1.5 px-3 py-1 bg-light-primary text-light-on-primary border border-light-outline-variant font-label text-[11px] hover:bg-light-primary-container"
                          >
                            <span>{t.commandBoard.openOnGithub}</span>
                            <ExternalLink className="w-3.5 h-3.5" />
                          </a>
                        )}
                      </div>
                    ))
                )}
              </div>
            </div>
          )}
        </main>
      </div>

      <Suspense fallback={null}>
        <TaskModal
          key={effectiveProjectId || "all-projects"}
          isOpen={isModalOpen}
          onClose={() => setIsModalOpen(false)}
          onSubmit={(data, autoRun) => createMutation.mutate({ data, autoRun })}
          isLoading={createMutation.isPending}
          defaultRepo={
            activeProject?.repo_full_name ||
            activeTask?.repo_full_name ||
            "NamiraAulia/gopos-app"
          }
          projects={projects}
        />

        <SentryModal
          isOpen={isSentryModalOpen}
          onClose={() => setIsSentryModalOpen(false)}
          defaultRepo={
            activeProject?.repo_full_name ||
            activeTask?.repo_full_name ||
            "NamiraAulia/gopos-app"
          }
          onTestTriggered={() => {
            qc.invalidateQueries({ queryKey: ["tasks"] });
          }}
        />

        <MorningDigestModal
          isOpen={isMorningDigestOpen}
          onClose={() => setIsMorningDigestOpen(false)}
        />

        <KPIModal
          isOpen={isKPIOpen}
          onClose={() => setIsKPIOpen(false)}
          activeRepo={activeTask?.repo_full_name}
        />
      </Suspense>
    </div>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider>
        <AuthProvider>
          <LoginGate>
            <DashboardContent />
          </LoginGate>
        </AuthProvider>
      </LanguageProvider>
    </QueryClientProvider>
  );
}

export default App;
