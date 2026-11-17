import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { customizationKey } from "../../ui/customization-api";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ApiError } from "../../shell/model";
import { tasksKey, detailKey } from "../tasks/queries";
import { addDays, todayMoscow } from "../tasks/quick-parser";
import type { Task, TaskDetail } from "../tasks/model";

export type TypeInput = components["schemas"]["TypeCreate"];
// These GET endpoints currently have no response_model in the server's OpenAPI.
// Keep their response shape at this boundary; all requests use the generated client.
export type CompanyType = Required<TypeInput> & {
  code: string;
  active: boolean;
  version: number;
  custom: boolean;
};
export type Choice = { id: string; label: string };
export type TypeCatalog = {
  items: CompanyType[];
  roles: Choice[];
  can_configure: boolean;
};
export type Field = components["schemas"]["FieldCreate"] & {
  id: string;
  key: string;
  active: boolean;
  version: number;
};
export type FieldsCatalog = { items: Field[]; can_configure: boolean };
export type FieldValues = Record<
  string,
  { value: string | boolean | null; version: number }
>;
export const typesKey = ["platform", "company-task-types"] as const;
export const fieldsKey = customizationKey;
export async function k10Result<T = unknown>(
  request: Promise<{ data?: unknown; error?: unknown; response: Response }>,
): Promise<T> {
  const response = await request;
  if (!response.response.ok || response.data === undefined) {
    const error = new ApiError(response.response.status);
    const detail = (response.error as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === "string") error.message = detail;
    throw error;
  }
  return response.data as T;
}
export function useCompanyTypes(all = false, enabled = true) {
  return useQuery({
    queryKey: [...typesKey, all],
    enabled,
    queryFn: async ({ signal }): Promise<TypeCatalog> =>
      k10Result<TypeCatalog>(
        api.GET("/v3/task-types/company", {
          params: { query: { all } },
          signal,
        }),
      ),
  });
}
export function useFields(entity: Field["entity"], enabled = true) {
  return useQuery({
    queryKey: [...fieldsKey, entity],
    enabled,
    queryFn: async ({ signal }): Promise<FieldsCatalog> =>
      k10Result<FieldsCatalog>(
        api.GET("/v3/custom-fields", { params: { query: { entity } }, signal }),
      ),
  });
}
export function typeDefaults(type?: CompanyType, today = todayMoscow()) {
  return {
    role: type?.role ?? "",
    priority: type?.priority ?? "normal",
    due_on: type?.due_days == null ? "" : addDays(today, type.due_days),
  };
}
export function fieldsForType(fields: Field[], code?: string | null) {
  return fields.filter(
    (field) => field.active && (!field.scope || field.scope === code),
  );
}
export function stageGroups(tasks: Task[], type: CompanyType) {
  const names = [
    ...type.stages,
    ...new Set(
      tasks
        .map((task) => task.stage || "")
        .filter((name) => !type.stages.includes(name)),
    ),
  ];
  return names.map((name) => ({
    key: name,
    label: name,
    items: tasks.filter((task) => (task.stage || "") === name),
  }));
}
export function useTaskStage() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      task,
      stage,
    }: {
      task: Pick<Task, "id" | "version">;
      stage: string | null;
    }) =>
      k10Result<TaskDetail>(
        api.PUT("/v3/tasks/{identity}/stage", {
          params: { path: { identity: task.id } },
          body: { version: task.version, stage },
        }),
      ),
    onSuccess: (task) => client.setQueryData(detailKey(task.id), task),
    onSettled: () => client.invalidateQueries({ queryKey: tasksKey }),
  });
}
