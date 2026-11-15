import type { components } from "../api/schema";
import { defaults as feedbackDefaults } from "../sections/feedback/model";
import { api } from "../api/client";
export type Prefs = Required<components["schemas"]["Prefs"]>;
export type Me = Omit<components["schemas"]["Me"], "prefs"> & { prefs: Prefs };
export type ObjectTab = components["schemas"]["ObjectTab"];
export type SearchItem = components["schemas"]["SearchItem"];
export class ApiError extends Error {
  constructor(public status: number) {
    super(String(status));
  }
}
export async function result<T>(
  request: Promise<{ data?: T; response: Response }>,
): Promise<T> {
  const { data, response } = await request;
  if (!response.ok || data === undefined) throw new ApiError(response.status);
  return data;
}
export const sessionKey = ["session"] as const;
export const getMe = async (): Promise<Me> => {
  const me = await result(api.GET("/v3/me"));
  return {
    ...me,
    prefs: {
      ...me.prefs,
      theme: me.prefs.theme ?? "system",
      accent: me.prefs.accent ?? "green",
      direction: me.prefs.direction ?? "a",
      collapsed: me.prefs.collapsed ?? false,
      density:
        String(me.prefs.density) === "comfortable"
          ? "comfort"
          : (me.prefs.density ?? "comfort"),
      open_tabs: me.prefs.open_tabs ?? [],
      pinned_sections: me.prefs.pinned_sections ?? [],
      tasks: me.prefs.tasks ?? {
        view: "list",
        scope: "team",
        overdue: false,
        assignee_id: "",
        source: "",
        status: "active",
      },
      sales: me.prefs.sales ?? {
        period: "30d",
        provider: "all",
        compare: "previous_period",
      },
      feedback: { ...feedbackDefaults, ...me.prefs.feedback },
      products: me.prefs.products ?? { layout: "table" },
    },
  };
};
export const objectSection = {
  product: "products",
  task: "tasks",
  table: "tables",
  report: "reports",
  knowledge: "team",
} as const;
export const objectPath = (item: Pick<ObjectTab, "kind" | "id">) =>
  `/${objectSection[item.kind]}/${encodeURIComponent(item.id)}`;
export function safeReturn(path: unknown) {
  return typeof path === "string" &&
    /^\/(?:home|tasks|products|sales|feedback|supply|finance|settings|new-products|team|autopilot|tables|reports|editor)(?:\/[A-Za-z0-9_%:-]+)?$/.test(
      path,
    )
    ? path
    : "/home";
}
export function addTab(tabs: ObjectTab[], item: ObjectTab): ObjectTab[] {
  return [
    ...tabs.filter((t) => t.id !== item.id || t.kind !== item.kind),
    item,
  ].slice(-20);
}
export const eventKeys = {
  ai_job: ["health", "ai", "myday", "feedback", "factory", "editor"],
  mp_action: ["health", "actions", "myday", "notifications", "feedback", "factory"],
  notification: ["notifications", "myday"],
  sync_completed: [
    "health",
    "myday",
    "products",
    "sales",
    "finance",
    "feedback",
  ],
  table_changed: ["tables", "reports", "search"],
  snapshot_updated: ["myday", "finance", "products"],
  task_changed: ["tasks", "myday", "search", "team"],
  chat_changed: ["team"],
  discussion_changed: ["team"],
} as const;
export const retryDelay = (attempt: number) =>
  Math.min(30_000, 1000 * 2 ** Math.min(attempt, 5));
export function actionNotice(kind: string, payload: Record<string, unknown>) {
  if (
    kind === "mp_action" &&
    ["failed", "verify_failed"].includes(String(payload.status))
  )
    return "actionFailed";
  if (kind === "mp_action" && payload.status === "draft")
    return "actionConfirmation";
  if (kind === "notification" && payload.kind === "approval.waiting")
    return "actionConfirmation";
  return null;
}
