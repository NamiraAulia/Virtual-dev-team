import axios from "axios";
import {
  getSyncAccessToken,
  getValidAccessToken,
} from "../infrastructure/auth/supabaseAuth";
import type {
  Task,
  TaskDetail,
  TaskCreateInput,
  TaskLogEntry,
  StandardPlan,
  PlanExportResponse,
  MeetingSummary,
  MorningDigest,
  KPISummaryResponse,
  EpisodicMemoryRecord,
  Project,
  ProjectAutonomyLevel,
  ProjectCreateInput,
  ScanResult,
  CodeHealthReport,
  BusinessLogicReport,
  AgentStateRecord,
} from "../types";

export const API_BASE_URL =
  import.meta.env.VITE_API_URL ||
  (typeof window !== "undefined" && window.location.hostname !== "localhost"
    ? "/api/v1"
    : "http://localhost:8000/api/v1");

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
  timeout: 120000, // 2 minutes default timeout
});

apiClient.interceptors.request.use(async (config) => {
  const token = await getValidAccessToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const url: string = error?.config?.url || "";
    if (
      status === 401 &&
      typeof window !== "undefined" &&
      !url.includes("/auth/me") &&
      !url.includes("/auth/config")
    ) {
      window.dispatchEvent(new CustomEvent("patchops:unauthorized"));
    }
    return Promise.reject(error);
  },
);

export interface AuthConfigResponse {
  login_required: boolean;
  supabase_login_enabled: boolean;
  api_key_enabled: boolean;
}

export interface WhoAmIResponse {
  kind: "owner" | "api_key" | "cron" | "dev";
  subject: string;
  user_id?: string | null;
}

export interface SafetyStatusResponse {
  autonomous_mode: boolean;
  autonomous_auto_merge: boolean;
  kill_switch_engaged: boolean;
  env_kill_switch: boolean;
  runtime_kill_switch: boolean;
  kill_switch_source?: string | null;
  updated_by?: string | null;
  reason?: string | null;
  updated_at?: string | null;
  daily_tokens: number;
  daily_cost_usd: number;
  daily_budget_usd: number;
  budget_tripped: boolean;
  task_max_tokens: number;
  max_loop_cycles: number;
}

export const api = {
  // Fetch tasks (optionally scoped by project_id)
  getTasks: async (projectId?: string | null): Promise<Task[]> => {
    const query = projectId
      ? `?project_id=${encodeURIComponent(projectId)}`
      : "";
    const response = await apiClient.get<Task[]>(`/tasks${query}`);
    return response.data;
  },

  // Multi-Project Workspace API
  getProjects: async (): Promise<Project[]> => {
    const response = await apiClient.get<Project[]>("/projects");
    return response.data;
  },

  createProject: async (payload: ProjectCreateInput): Promise<Project> => {
    const response = await apiClient.post<Project>("/projects", payload);
    return response.data;
  },

  updateProject: async (
    projectId: string,
    payload: { autonomy_level?: ProjectAutonomyLevel; name?: string },
  ): Promise<Project> => {
    const response = await apiClient.patch<Project>(
      `/projects/${projectId}`,
      payload,
    );
    return response.data;
  },

  scanProject: async (
    projectId: string,
    language: string = "id",
    force: boolean = false,
  ): Promise<ScanResult> => {
    const response = await apiClient.post<ScanResult>(
      `/projects/${projectId}/scan`,
      { max_files: 20, language, force },
    );
    return response.data;
  },

  getProjectHealth: async (
    projectId: string,
    maxFiles: number = 60,
  ): Promise<CodeHealthReport> => {
    const response = await apiClient.get<CodeHealthReport>(
      `/projects/${projectId}/health?max_files=${maxFiles}`,
    );
    return response.data;
  },

  extractBusinessLogic: async (
    projectId: string,
    language: string = "id",
    maxFiles: number = 60,
  ): Promise<BusinessLogicReport> => {
    const response = await apiClient.get<BusinessLogicReport>(
      `/projects/${projectId}/business-logic?language=${encodeURIComponent(language)}&max_files=${maxFiles}`,
    );
    return response.data;
  },

  extractLocalBusinessLogic: async (
    projectId: string,
    files: Record<string, string>,
    repoName?: string,
    language: string = "id",
  ): Promise<BusinessLogicReport> => {
    const response = await apiClient.post<BusinessLogicReport>(
      `/projects/${projectId}/business-logic/local`,
      { files, repo_name: repoName, language },
    );
    return response.data;
  },

  getProjectAgentStates: async (
    projectId: string,
  ): Promise<AgentStateRecord[]> => {
    const response = await apiClient.get<AgentStateRecord[]>(
      `/projects/${projectId}/agent-states`,
    );
    return response.data;
  },

  // Human-in-the-loop gate for scanner-proposed tasks
  approveProposedTask: async (taskId: string): Promise<Task> => {
    const response = await apiClient.post<Task>(
      `/tasks/${taskId}/approve-proposed`,
    );
    return response.data;
  },

  rejectProposedTask: async (
    taskId: string,
    reason?: string,
  ): Promise<Task> => {
    const response = await apiClient.post<Task>(
      `/tasks/${taskId}/reject-proposed`,
      {
        reason,
      },
    );
    return response.data;
  },

  // Fetch task detail with patches
  getTask: async (taskId: string): Promise<TaskDetail> => {
    const response = await apiClient.get<TaskDetail>(`/tasks/${taskId}`);
    return response.data;
  },

  // Create new task
  createTask: async (payload: TaskCreateInput): Promise<Task> => {
    const response = await apiClient.post<Task>("/tasks", payload);
    return response.data;
  },

  // Trigger autonomous AI exploration (with 3-minute timeout for multi-turn agentic loop)
  runTask: async (
    taskId: string,
    language: string = "en",
    model: string = "gemini-flash-latest",
  ): Promise<Task> => {
    const response = await apiClient.post<Task>(
      `/tasks/${taskId}/run?language=${encodeURIComponent(language)}&model=${encodeURIComponent(model)}&async_patch=true`,
      null,
      {
        timeout: 300000,
      },
    );
    return response.data;
  },

  // Approve patch & open Draft Pull Request on ai-fix/* branch
  approveTask: async (
    taskId: string,
    language: string = "id",
  ): Promise<{ task: Task; pr_url: string }> => {
    const response = await apiClient.post<{ task: Task; pr_url: string }>(
      `/tasks/${taskId}/approve?language=${encodeURIComponent(language)}`,
    );
    return response.data;
  },

  // Re-verify existing patches (AST + targeted sandbox + QA) with 0 LLM tokens
  verifyTaskPatches: async (
    taskId: string,
    language: string = "id",
  ): Promise<Task> => {
    const response = await apiClient.post<Task>(
      `/tasks/${taskId}/verify?language=${encodeURIComponent(language)}`,
    );
    return response.data;
  },

  // Download unified .patch file (Mode Intip / read-only)
  downloadPatch: async (taskId: string): Promise<void> => {
    const response = await apiClient.get<string>(`/tasks/${taskId}/patch`, {
      responseType: "text",
    });
    const blob = new Blob([response.data], {
      type: "text/x-diff;charset=utf-8",
    });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `task-${taskId.slice(0, 8)}.patch`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // Reject task
  rejectTask: async (taskId: string, reason?: string): Promise<Task> => {
    const response = await apiClient.post<Task>(`/tasks/${taskId}/reject`, {
      reason,
    });
    return response.data;
  },

  // Reset task back to pending
  resetTask: async (taskId: string): Promise<Task> => {
    const response = await apiClient.post<Task>(`/tasks/${taskId}/reset`);
    return response.data;
  },

  // Delete task
  deleteTask: async (taskId: string): Promise<void> => {
    await apiClient.delete(`/tasks/${taskId}`);
  },

  // Get audit logs for task
  getTaskLogs: async (taskId: string): Promise<TaskLogEntry[]> => {
    const response = await apiClient.get<TaskLogEntry[]>(
      `/tasks/${taskId}/logs`,
    );
    return response.data;
  },

  // Get SSE stream URL for real-time task logs
  getTaskStreamUrl: (taskId: string): string => {
    const token = getSyncAccessToken();
    const qs = token ? `?access_token=${encodeURIComponent(token)}` : "";
    return `${API_BASE_URL}/tasks/${taskId}/stream${qs}`;
  },

  // Health check
  checkHealth: async (): Promise<{ status: string; message: string }> => {
    try {
      const response = await apiClient.get("/health");
      return response.data;
    } catch {
      const response = await axios.get("http://localhost:8000/health");
      return response.data;
    }
  },

  // Plan-First & Multi-Role API calls (Fase 2 & Fase 3)
  getPlan: async (taskId: string): Promise<StandardPlan | null> => {
    try {
      const response = await apiClient.get<StandardPlan>(
        `/tasks/${taskId}/plan`,
      );
      return response.data;
    } catch {
      return null;
    }
  },

  generatePlan: async (
    taskId: string,
    language: string = "id",
    model?: string,
  ): Promise<StandardPlan> => {
    const modelParam = model ? `&model=${encodeURIComponent(model)}` : "";
    const response = await apiClient.post<StandardPlan>(
      `/tasks/${taskId}/plan/generate?language=${encodeURIComponent(language)}${modelParam}`,
      null,
      { timeout: 300000 },
    );
    return response.data;
  },

  exportPlan: async (taskId: string): Promise<PlanExportResponse> => {
    const response = await apiClient.get<PlanExportResponse>(
      `/tasks/${taskId}/plan/export`,
    );
    return response.data;
  },

  decidePlan: async (
    taskId: string,
    decision: "approve" | "revise" | "reject" | "complete_analysis",
    selectedOption?: string,
    notes?: string,
    autoGeneratePatch: boolean = true,
    language: string = "id",
    model?: string,
  ): Promise<Task> => {
    const response = await apiClient.post<Task>(
      `/tasks/${taskId}/decide`,
      {
        decision,
        selected_option: selectedOption,
        notes,
        auto_generate_patch: decision === "approve" ? autoGeneratePatch : false,
        async_patch: decision === "approve" ? autoGeneratePatch : false,
        language,
        model,
      },
      { timeout: 300000 },
    );
    return response.data;
  },

  chatWithRole: async (
    taskId: string,
    role: string,
    message: string,
    language: string = "id",
    history: Array<{ sender: string; text: string }> = [],
  ): Promise<{ role: string; message: string; skills_used?: string[] }> => {
    const response = await apiClient.post(
      `/tasks/${taskId}/chat?language=${encodeURIComponent(language)}`,
      {
        role,
        message,
        history,
      },
    );
    return response.data;
  },

  conductMeeting: async (
    taskId: string,
    language: string = "id",
    topic?: string,
  ): Promise<MeetingSummary> => {
    const response = await apiClient.post(
      `/tasks/${taskId}/meeting?language=${encodeURIComponent(language)}`,
      topic && topic.trim() ? { topic: topic.trim() } : {},
    );
    return response.data;
  },

  getMorningDigest: async (language: string = "id"): Promise<MorningDigest> => {
    const response = await apiClient.get(
      `/digest/morning?language=${encodeURIComponent(language)}`,
    );
    return response.data;
  },

  getKPISummary: async (): Promise<KPISummaryResponse> => {
    const response = await apiClient.get("/kpi/summary");
    return response.data;
  },

  createEpisodicMemory: async (payload: {
    repo_full_name?: string;
    source?: string;
    lesson: string;
    tags?: string[];
  }): Promise<EpisodicMemoryRecord> => {
    const response = await apiClient.post("/kpi/memories", payload);
    return response.data;
  },

  deleteEpisodicMemory: async (memoryId: string): Promise<void> => {
    await apiClient.delete(`/kpi/memories/${encodeURIComponent(memoryId)}`);
  },

  getAuthConfig: async (): Promise<AuthConfigResponse> => {
    const response = await apiClient.get<AuthConfigResponse>("/auth/config");
    return response.data;
  },

  getWhoAmI: async (): Promise<WhoAmIResponse> => {
    const response = await apiClient.get<WhoAmIResponse>("/auth/me");
    return response.data;
  },

  getSafetyStatus: async (): Promise<SafetyStatusResponse> => {
    const response = await apiClient.get<SafetyStatusResponse>("/safety/status");
    return response.data;
  },

  toggleKillSwitch: async (
    engaged: boolean,
    reason?: string,
  ): Promise<SafetyStatusResponse> => {
    const response = await apiClient.post<SafetyStatusResponse>(
      "/safety/kill-switch",
      { engaged, reason },
    );
    return response.data;
  },
};
