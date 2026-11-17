import type { QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { v6 } from "../../i18n/v6";
import type { Task } from "./model";
import type { operations } from "../../api/schema";
export type TaskListQuery = NonNullable<
  operations["listing_v3_tasks_get"]["parameters"]["query"]
>;
export type CreatedTaskEvent = { task: Task; handled: boolean };
/** Ask the existing list endpoint with the exact view filters; no guessed ownership. */
export async function createdTaskVisible(task: Task, query: TaskListQuery) {
  let cursor: string | undefined;
  do {
    const page = await result(
      api.GET("/v3/tasks", {
        params: {
          query: { ...query, q: query.q || task.title, cursor, limit: 200 },
        },
      }),
    );
    if (page.items.some((item) => item.id === task.id)) return true;
    cursor = page.next_cursor ?? undefined;
  } while (cursor);
  return false;
}
export async function announceTaskCreated(client: QueryClient, task: Task) {
  await Promise.all([
    client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
    client.invalidateQueries({ queryKey: ["platform", "myday"] }),
    client.invalidateQueries({ queryKey: ["platform", "search"] }),
  ]);
  const detail: CreatedTaskEvent = { task, handled: false };
  window.dispatchEvent(new CustomEvent("platform:task-created", { detail }));
  if (!detail.handled) {
    toast.success(v6.created);
    window.dispatchEvent(
      new CustomEvent("platform:inspect-task", { detail: task }),
    );
  }
}
