import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { TaskLogEntry } from "../types";

/**
 * Subscribes to the backend SSE stream while a task is actively exploring
 * and updates React Query caches in real time.
 */
export function useTaskStream(taskId: string, isExploring: boolean): void {
  const qc = useQueryClient();

  useEffect(() => {
    if (!taskId || !isExploring) return;

    const streamUrl = api.getTaskStreamUrl(taskId);
    const eventSource = new EventSource(streamUrl);

    eventSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload.type === "log") {
          qc.setQueryData<TaskLogEntry[]>(
            ["task_logs", taskId],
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
        } else if (payload.type === "tool_call" && payload.data) {
          const stepNum = Number(payload.data.step || 1);
          const toolName = String(payload.data.tool || "tool");
          const syntheticLog: TaskLogEntry = {
            id: `sse-${taskId}-${stepNum}-${toolName}`,
            task_id: taskId,
            step_number: stepNum,
            tool_name: toolName,
            tool_input: (payload.data.input as Record<string, unknown>) || {},
            tool_output: String(payload.data.output_preview || ""),
            created_at: new Date().toISOString(),
          };
          qc.setQueryData<TaskLogEntry[]>(
            ["task_logs", taskId],
            (oldLogs = []) => {
              const exists = oldLogs.some(
                (l) =>
                  l.step_number === syntheticLog.step_number &&
                  l.tool_name === syntheticLog.tool_name,
              );
              if (exists) return oldLogs;
              return [...oldLogs, syntheticLog];
            },
          );
        } else if (
          payload.type === "patch_ready" ||
          payload.type === "status_changed" ||
          payload.type === "status" ||
          payload.type === "exploration_failed" ||
          payload.type === "plan_ready"
        ) {
          qc.invalidateQueries({ queryKey: ["task", taskId] });
          qc.invalidateQueries({ queryKey: ["tasks"] });
          qc.invalidateQueries({ queryKey: ["task_logs", taskId] });
          qc.invalidateQueries({ queryKey: ["plan", taskId] });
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
  }, [taskId, isExploring, qc]);
}
