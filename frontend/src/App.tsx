import { useState, useEffect, lazy, Suspense } from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { GitPullRequest, ExternalLink, Plus } from "lucide-react";
import axios from "axios";
import { api } from "./api/client";
import type {
  TaskCreateInput,
  Task,
  TaskLogEntry,
  TaskDetail,
  StandardPlan,
  Project,
  ProjectCreateInput,
} from "./types";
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
  const { language, t } = useLanguage();
  const [selectedTaskId, setSelectedTaskIdState] = useState<string | null>(
    () => {
      try {
        return localStorage.getItem("virtual_dev_team_selected_task") || null;
      } catch {
        return null;
      }
    },
  );

  const setSelectedTaskId = (taskId: string | null) => {
    setSelectedTaskIdState(taskId);
    try {
      if (taskId) {
        localStorage.setItem("virtual_dev_team_selected_task", taskId);
      } else {
        localStorage.removeItem("virtual_dev_team_selected_task");
      }
    } catch {
      // Ignore storage error
    }
  };

  const [selectedModel, setSelectedModelState] = useState<string>(() => {
    return localStorage.getItem("patchops_ai_model") || "gemini-flash-latest";
  });

  const setSelectedModel = (modelId: string) => {
    setSelectedModelState(modelId);
    try {
      localStorage.setItem("patchops_ai_model", modelId);
    } catch {
      // Ignore localStorage write error
    }
  };

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSentryModalOpen, setIsSentryModalOpen] = useState(false);
  const [isMorningDigestOpen, setIsMorningDigestOpen] = useState(false);
  const [isKPIOpen, setIsKPIOpen] = useState(false);
  const [isBackendConnected, setIsBackendConnected] = useState(true);
  const [currentTab, setCurrentTab] = useState<SidebarTab>("dashboard");

  const [selectedProjectId, setSelectedProjectIdState] = useState<
    string | null
  >(() => {
    try {
      return localStorage.getItem("virtual_dev_team_selected_project") || null;
    } catch {
      return null;
    }
  });

  const setSelectedProjectId = (projectId: string | null) => {
    setSelectedProjectIdState(projectId);
    setSelectedTaskId(null);
    try {
      if (projectId) {
        localStorage.setItem("virtual_dev_team_selected_project", projectId);
      } else {
        localStorage.removeItem("virtual_dev_team_selected_project");
      }
    } catch {
      // Ignore storage error
    }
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

  // 3. Fetch active task detail & patches (no polling needed - handled via SSE)
  const { data: taskDetail } = useQuery({
    queryKey: ["task", effectiveTaskId],
    queryFn: () => (effectiveTaskId ? api.getTask(effectiveTaskId) : null),
    enabled: !!effectiveTaskId,
  });

  const activeTask =
    taskDetail?.task ||
    tasks.find((t) => t.id === effectiveTaskId) ||
    (tasks.length > 0 ? tasks[0] : undefined);
  const activePatches = taskDetail?.patches || [];
  const isExploring = activeTask?.status === "exploring";

  const { data: taskLogs = [], isLoading: isLogsLoading } = useQuery({
    queryKey: ["task_logs", effectiveTaskId],
    queryFn: () => (effectiveTaskId ? api.getTaskLogs(effectiveTaskId) : []),
    enabled: !!effectiveTaskId,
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
  useEffect(() => {
    if (!effectiveTaskId || !isExploring) return;

    const streamUrl = api.getTaskStreamUrl(effectiveTaskId);
    const eventSource = new EventSource(streamUrl);

    eventSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload.type === "log") {
          qc.setQueryData<TaskLogEntry[]>(
            ["task_logs", effectiveTaskId],
            (oldLogs = []) => {
              const exists = oldLogs.some(
                (l) =>
                  l.step_number === payload.data.step_number &&
                  l.tool_name === payload.data.tool_name,
              );
              if (exists) return oldLogs;
              return [...oldLogs, payload.data];
            },
          );
        } else if (
          payload.type === "patch_ready" ||
          payload.type === "status_changed" ||
          payload.type === "exploration_failed" ||
          payload.type === "plan_ready"
        ) {
          qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
          qc.invalidateQueries({ queryKey: ["tasks"] });
          qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
          qc.invalidateQueries({ queryKey: ["plan", effectiveTaskId] });
        }
      } catch {
        // Ping or non-json message
      }
    };

    eventSource.onerror = () => {
      // EventSource automatically retries on disconnect
    };

    return () => {
      eventSource.close();
    };
  }, [effectiveTaskId, isExploring, qc]);

  // Mutations
  const createMutation = useMutation({
    mutationFn: async ({
      data,
    }: {
      data: TaskCreateInput;
      autoRun: boolean;
    }) => {
      const matchedProjectId =
        data.project_id ||
        projects.find((p) => p.repo_full_name === data.repo_full_name)?.id ||
        effectiveProjectId ||
        undefined;
      return await api.createTask({ ...data, project_id: matchedProjectId });
    },
    onSuccess: (newTask, { autoRun }) => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      setSelectedTaskId(newTask.id);
      if (autoRun) {
        runMutation.mutate({
          taskId: newTask.id,
          language,
          model: selectedModel,
        });
      }
    },
  });

  const runMutation = useMutation({
    mutationFn: ({
      taskId,
      language,
      model,
    }: {
      taskId: string;
      language: string;
      model: string;
    }) => api.runTask(taskId, language, model),
    onMutate: async ({ taskId }) => {
      qc.setQueryData<TaskDetail | null>(["task", taskId], (old) => {
        if (!old) return old;
        return { ...old, task: { ...old.task, status: "exploring" } };
      });
    },
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", vars.taskId] });
      qc.invalidateQueries({ queryKey: ["plan", vars.taskId] });
      qc.invalidateQueries({ queryKey: ["task_logs", vars.taskId] });
    },
    onError: (err: unknown) => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
      let detail = "Error occurred";
      if (axios.isAxiosError(err)) {
        detail = err.response?.data?.detail || err.message;
      } else if (err instanceof Error) {
        detail = err.message;
      }
      alert(`Autonomous AI Error: ${detail}`);
    },
  });

  const resetMutation = useMutation({
    mutationFn: (taskId: string) => api.resetTask(taskId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["plan", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (taskId: string) => api.deleteTask(taskId),
    onSuccess: (_data, deletedId) => {
      if (selectedTaskId === deletedId) {
        setSelectedTaskId(null);
      }
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });

  const approveMutation = useMutation({
    mutationFn: ({
      taskId,
      language: lang,
    }: {
      taskId: string;
      comment?: string;
      language: string;
    }) => api.approveTask(taskId, lang),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
    },
    onError: (err: unknown) => {
      let detail = "Gagal membuat Draft PR";
      if (axios.isAxiosError(err)) {
        detail = err.response?.data?.detail || err.message;
      } else if (err instanceof Error) {
        detail = err.message;
      }
      alert(`Draft PR Error: ${detail}`);
    },
  });

  const rejectMutation = useMutation({
    mutationFn: ({ taskId, reason }: { taskId: string; reason?: string }) =>
      api.rejectTask(taskId, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["plan", effectiveTaskId] });
    },
  });

  const generatePlanMutation = useMutation({
    mutationFn: (taskId: string) =>
      api.generatePlan(taskId, language, selectedModel),
    onSuccess: (newPlan) => {
      qc.setQueryData(["plan", effectiveTaskId], newPlan);
      qc.invalidateQueries({ queryKey: ["plan", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
    onError: (err: unknown) => {
      let detail = "Gagal membuat plan";
      if (axios.isAxiosError(err)) {
        detail = err.response?.data?.detail || err.message;
      } else if (err instanceof Error) {
        detail = err.message;
      }
      alert(`Generate Plan Error: ${detail}`);
    },
  });

  const decidePlanMutation = useMutation({
    mutationFn: ({
      taskId,
      decision,
      selectedOption,
      notes,
    }: {
      taskId: string;
      decision: "approve" | "revise" | "reject";
      selectedOption?: string;
      notes?: string;
    }) =>
      api.decidePlan(
        taskId,
        decision,
        selectedOption,
        notes,
        decision === "approve",
        language,
        selectedModel,
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["plan", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
    },
    onError: (err: unknown) => {
      let detail = "Gagal merekam keputusan";
      if (axios.isAxiosError(err)) {
        detail = err.response?.data?.detail || err.message;
      } else if (err instanceof Error) {
        detail = err.message;
      }
      alert(`Decision Error: ${detail}`);
    },
  });

  const scanProjectMutation = useMutation({
    mutationFn: (projectId: string) => api.scanProject(projectId, language),
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      alert(result.message);
    },
  });

  const createProjectMutation = useMutation({
    mutationFn: (payload: ProjectCreateInput) => api.createProject(payload),
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      setSelectedProjectId(created.id);
    },
  });

  const approveProposedMutation = useMutation({
    mutationFn: (taskId: string) => api.approveProposedTask(taskId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
    },
  });

  const rejectProposedMutation = useMutation({
    mutationFn: ({ taskId, reason }: { taskId: string; reason?: string }) =>
      api.rejectProposedTask(taskId, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
    },
  });

  const activeRepo =
    activeTask?.repo_full_name.split("/")[1] ||
    activeTask?.repo_full_name ||
    "gopos-app";

  return (
    <div className="min-h-screen bg-slate-50 flex text-slate-900">
      <Sidebar
        currentTab={currentTab}
        onTabChange={setCurrentTab}
        isBackendConnected={isBackendConnected}
        selectedModel={selectedModel}
        onModelChange={setSelectedModel}
        projects={projects}
        selectedProjectId={selectedProjectId}
        onProjectChange={setSelectedProjectId}
        onScanProject={(pid) => scanProjectMutation.mutate(pid)}
        isScanningProject={scanProjectMutation.isPending}
        onCreateProject={async (payload) => {
          await createProjectMutation.mutateAsync(payload);
        }}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <Header
          onNewTaskClick={() => setIsModalOpen(true)}
          onSentryClick={() => setIsSentryModalOpen(true)}
          onMorningDigestClick={() => setIsMorningDigestOpen(true)}
          onKPIClick={() => setIsKPIOpen(true)}
          isBackendConnected={isBackendConnected}
          activeRepo={activeRepo}
        />

        <main className="flex-1 p-6 space-y-5 overflow-y-auto">
          <PipelineStages
            status={activeTask?.status}
            hasPatches={activePatches.length > 0}
            hasPr={!!activeTask?.pr_number}
          />

          {currentTab === "dashboard" && (
            <div className="space-y-5">
              <LiveTurnBanner
                status={activeTask?.status}
                logs={taskLogs}
                isExploring={isExploring}
              />

              <MiniOffice2D
                status={activeTask?.status}
                logs={taskLogs}
                isExploring={isExploring}
                onOpenFullOffice={() => setCurrentTab("office")}
              />

              <div className="flex items-center justify-between bg-white border border-slate-200 px-4 py-2 rounded-xl text-xs font-mono shadow-xs">
                <div className="flex items-center gap-2 overflow-x-auto max-w-full">
                  <span className="text-slate-400 font-bold uppercase text-[10px]">
                    {t.commandBoard.activeTaskLabel}
                  </span>
                  {tasks.map((taskItem) => (
                    <div
                      key={taskItem.id}
                      className={`inline-flex items-center rounded-lg text-xs font-mono font-medium transition-all ${
                        taskItem.id === effectiveTaskId
                          ? "bg-indigo-50 text-indigo-700 font-bold border border-indigo-200 shadow-2xs"
                          : "text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      <button
                        onClick={() => setSelectedTaskId(taskItem.id)}
                        className="px-2.5 py-1 truncate max-w-[180px] cursor-pointer text-left"
                        title={taskItem.title}
                      >
                        {taskItem.title}
                      </button>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          if (
                            window.confirm(`Hapus task "${taskItem.title}"?`)
                          ) {
                            deleteMutation.mutate(taskItem.id);
                          }
                        }}
                        disabled={deleteMutation.isPending}
                        className="pr-2 pl-0.5 py-1 text-slate-400 hover:text-rose-600 cursor-pointer disabled:opacity-50"
                        title="Hapus task"
                        aria-label={`Hapus ${taskItem.title}`}
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>

                <button
                  onClick={() => setIsModalOpen(true)}
                  className="flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-bold text-xs shrink-0 pl-3 border-l border-slate-200 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{t.commandBoard.newButton}</span>
                </button>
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
                isDecideLoading={decidePlanMutation.isPending}
                isGenerateLoading={generatePlanMutation.isPending}
              />

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-5 space-y-4">
                  <RCAPanel
                    task={activeTask}
                    patches={activePatches}
                    logs={taskLogs}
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

          {currentTab === "office" && (
            <Suspense
              fallback={
                <div className="p-8 text-center text-xs text-slate-500">
                  Loading 2D Office...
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
            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div className="flex items-center gap-2">
                  <GitPullRequest className="w-5 h-5 text-indigo-600" />
                  <h2 className="text-sm font-bold text-slate-900">
                    {t.commandBoard.prSectionTitle}
                  </h2>
                </div>
              </div>

              <div className="divide-y divide-slate-100">
                {tasks.filter(
                  (taskItem) =>
                    taskItem.status === "approved" ||
                    taskItem.status === "pr_created" ||
                    taskItem.status === "merged_deploying" ||
                    taskItem.status === "healed_verified" ||
                    taskItem.status === "auto_rolled_back" ||
                    taskItem.pr_number,
                ).length === 0 ? (
                  <div className="py-8 text-center text-xs text-slate-400 font-mono">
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
                        className="py-3 flex items-center justify-between flex-wrap gap-2 text-xs font-mono"
                      >
                        <div>
                          <div className="font-bold text-slate-900">
                            {taskItem.title}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {taskItem.repo_full_name} •{" "}
                            {taskItem.pr_number
                              ? `PR #${taskItem.pr_number}`
                              : "Mode Intip"}
                          </div>
                        </div>

                        {taskItem.pr_url && (
                          <a
                            href={taskItem.pr_url}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center gap-1.5 px-3 py-1 bg-indigo-50 text-indigo-700 rounded-lg border border-indigo-200 font-bold hover:bg-indigo-100"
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
        />

        <SentryModal
          isOpen={isSentryModalOpen}
          onClose={() => setIsSentryModalOpen(false)}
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
