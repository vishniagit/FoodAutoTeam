import { api } from "../api/client";
import type { components } from "../api/schema";
import { q9 } from "../i18n/q9";
export type Entity = components["schemas"]["FieldCreate"]["entity"];
export type FieldType = components["schemas"]["FieldCreate"]["type"];
export type Registry =
  components["schemas"]["apps__api__domains__platform_v3__customization__ViewCreate"]["registry"];
export const registryPermissions: Record<Registry, string> = {
  products: "catalog.read",
  tasks: "tasks.read",
  expenses: "finance.read",
  suppliers: "suppliers.read",
  supply: "procurement.read",
  feedback: "catalog.read",
  sales: "catalog.read",
  finance: "finance.read",
};
export type ViewState = Record<string, unknown>;
export type SavedView = {
  id: string;
  name: string;
  registry: Registry;
  shared: boolean;
  mine: boolean;
  can_edit: boolean;
  state: ViewState;
  position: number;
  version: number;
};
export type CustomField = {
  id: string;
  entity: Entity;
  scope?: string | null;
  key: string;
  label: string;
  type: FieldType;
  options: string[];
  required: boolean;
  position: number;
  active: boolean;
  version: number;
};
export type FieldValue = {
  value: string | number | boolean | null;
  version: number;
};
export type ObjectValues = Record<string, FieldValue>;
export type FieldValues = Record<string, ObjectValues>;
export const customizationKey = ["platform", "customization"] as const;
export async function customizationResult<T>(
  request: Promise<{ data?: unknown; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok || data === undefined) {
    const body = (error ??
      (response.bodyUsed
        ? null
        : await response
            .clone()
            .json()
            .catch(() => null))) as { detail?: unknown } | null;
    const detail = body?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((v: { msg?: string }) => v.msg).join("; ")
          : q9.failed,
    );
  }
  return data as T;
}
export const readViews = (registry: Registry) =>
  customizationResult<{ items: SavedView[] }>(
    api.GET("/v3/views", { params: { query: { registry } } }),
  );
export const readFields = (entity: Entity, all = false) =>
  customizationResult<{ items: CustomField[]; can_configure: boolean }>(
    api.GET("/v3/custom-fields", { params: { query: { entity, all } } }),
  ).then((data) => {
    if (!Array.isArray(data.items)) throw new Error(q9.failed);
    return data;
  });
export const readValues = (entity: Entity, ids: string[]) =>
  customizationResult<{ items: FieldValues }>(
    api.GET("/v3/custom-fields/values", {
      params: { query: { entity, ids: ids.join(",") } },
    }),
  );
export function stableState(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stableState).join(",")}]`;
  if (value && typeof value === "object")
    return `{${Object.entries(value)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => `${JSON.stringify(k)}:${stableState(v)}`)
      .join(",")}}`;
  return JSON.stringify(value) ?? "null";
}
