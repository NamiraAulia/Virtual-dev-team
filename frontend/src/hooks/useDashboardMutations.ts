import { useMutation, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { api } from "../api/client";
import type {
  Project,
  ProjectCreateInput,
  TaskCreateInput,
  TaskDetail,
} from "../types";

function extractErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    return err.response?.data?.detail || err.message || fallback;
  }
  if (err instanceof Error) {
    return err.message || fallback;
  }
  return fallback;
}

interface UseDashboardMutationsParams {
  projects: Project[];
  effectiveProjectId: string | null;
  selectedProjectId: string | null;
  selectedTaskId: string | null;
  effectiveTaskId: string;
  language: string;
  selectedModel: string;
  setSelectedTaskId: (id: string | null) => void;
  setSelectedProjectId: (id: string | null) => void;
}

/**
 * Centralizes all task and project mutations for the dashboard.
 */
export function useDashboardMutations({
  projects,
  effectiveProjectId,
  selectedProjectId,
  selectedTaskId,
  effectiveTaskId,
  language,
  selectedModel,
  setSelectedTaskId,
  setSelectedProjectId,
}: UseDashboardMutationsParams) {
  const qc = useQueryClient();

  const invalidateTaskContext = (taskId: string) => {
    qc.invalidateQueries({ queryKey: ["tasks"] });
    qc.invalidateQueries({ queryKey: ["task", taskId] });
    qc.invalidateQueries({ queryKey: ["plan", taskId] });
    qc.invalidateQueries({ queryKey: ["task_logs", taskId] });
  };

  const runMutation = useMutation({
    mutationFn: ({
      taskId,
      language: lang,
      model,
    }: {
      taskId: string;
      language: string;
      model: string;
    }) => api.runTask(taskId, lang, model),
    onMutate: async ({ taskId }) => {
      qc.setQueryData<TaskDetail | null>(["task", taskId], (old) => {
        if (!old) return old;
        return { ...old, task: { ...old.task, status: "exploring" } };
      });
    },
    onSuccess: (_data, vars) => {
      invalidateTaskContext(vars.taskId);
    },
    onError: (err: unknown) => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["task_logs", effectiveTaskId] });
      alert(`Autonomous AI Error: ${extractErrorMessage(err, "Error occurred")}`);
    },
  });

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

  const resetMutation = useMutation({
    mutationFn: (taskId: string) => api.resetTask(taskId),
    onSuccess: () => invalidateTaskContext(effectiveTaskId),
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
      alert(`Draft PR Error: ${extractErrorMessage(err, "Gagal membuat Draft PR")}`);
    },
  });

  const rejectMutation = useMutation({
    mutationFn: ({ taskId, reason }: { taskId: string; reason?: string }) =>
      api.rejectTask(taskId, reason),
    onSuccess: () => invalidateTaskContext(effectiveTaskId),
  });

  const generatePlanMutation = useMutation({
    mutationFn: (taskId: string) =>
      api.generatePlan(taskId, language, selectedModel),
    onMutate: async (taskId: string) => {
      qc.setQueryData<TaskDetail | null>(["task", taskId], (old) => {
        if (!old) return old;
        return { ...old, task: { ...old.task, status: "exploring" } };
      });
    },
    onSuccess: (newPlan, taskId) => {
      qc.setQueryData(["plan", taskId], newPlan);
      invalidateTaskContext(taskId);
    },
    onError: (err: unknown, taskId) => {
      invalidateTaskContext(taskId);
      alert(`Generate Plan Error: ${extractErrorMessage(err, "Gagal membuat plan")}`);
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
      decision: "approve" | "revise" | "reject" | "complete_analysis";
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
    onMutate: async ({ taskId, decision }) => {
      if (decision === "approve" || decision === "revise") {
        qc.setQueryData<TaskDetail | null>(["task", taskId], (old) => {
          if (!old) return old;
          return { ...old, task: { ...old.task, status: "exploring" } };
        });
      }
    },
    onSuccess: (_data, vars) => invalidateTaskContext(vars.taskId || effectiveTaskId),
    onError: (err: unknown, vars) => {
      invalidateTaskContext(vars.taskId || effectiveTaskId);
      alert(`Decision Error: ${extractErrorMessage(err, "Gagal merekam keputusan")}`);
    },
  });

  const scanProjectMutation = useMutation({
    mutationFn: ({ projectId, force = false }: { projectId: string; force?: boolean }) =>
      api.scanProject(projectId, language, force),
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      if (result.health_report) {
        qc.setQueryData(["project_health", result.project_id], result.health_report);
      }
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

  const updateProjectMutation = useMutation({
    mutationFn: ({
      projectId,
      autonomy_level,
    }: {
      projectId: string;
      autonomy_level: "analysis_only" | "pr_only" | "auto_merge";
    }) => api.updateProject(projectId, { autonomy_level }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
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

  const verifyPatchesMutation = useMutation({
    mutationFn: ({ taskId, language: lang }: { taskId: string; language?: string }) =>
      api.verifyTaskPatches(taskId, lang),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["task", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["patches", effectiveTaskId] });
      qc.invalidateQueries({ queryKey: ["logs", effectiveTaskId] });
    },
  });

  return {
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
  };
}
