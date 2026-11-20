import { migrateAccent } from "../ui/safe-accents";
import type { components } from "../api/schema";
import { defaults as feedbackDefaults } from "../sections/feedback/model";
import { api } from "../api/client";
import { migrateLayouts } from "../experience/blocks";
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
      accent:
        me.prefs.appearance_v6 === true
          ? (me.prefs.accent ?? "graphite")
          : migrateAccent(me.prefs.accent ?? "graphite", me.id),
      direction: "b",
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
      reduced_motion: me.prefs.reduced_motion ?? false,
      screen_layouts: migrateLayouts(me.prefs.screen_layouts ?? {}),
      pinned_blocks: me.prefs.pinned_blocks ?? [],
      help_progress: me.prefs.help_progress ?? {},
      object_paths: me.prefs.object_paths ?? {},
      tables: me.prefs.tables ?? {},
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
export const objectPath = (item: Pick<SearchItem, "kind" | "id">) =>
  item.kind === "supplier" || item.kind === "purchase_order"
    ? `/supply?tab=${item.kind === "supplier" ? "suppliers" : "orders"}&selected=${encodeURIComponent(item.id)}`
    : `/${objectSection[item.kind]}/${encodeURIComponent(item.id)}`;
export function actionReturn(path: unknown): string | null {
  if (typeof path !== "string" || !path.startsWith("/factory?")) return null;
  const url = new URL(path, "https://platform.invalid");
  const action = url.searchParams.get("action");
  if (
    url.hash ||
    url.searchParams.get("tab") !== "queue" ||
    [...url.searchParams.keys()].some(
      (key) => !["tab", "action"].includes(key),
    ) ||
    (action && !/^[\w:-]{1,128}$/.test(action))
  )
    return null;
  return `/factory?${new URLSearchParams({ tab: "queue", ...(action ? { action } : {}) })}`;
}
export function factoryReturn(path: unknown): string | null {
  if (typeof path !== "string" || !path.startsWith("/factory?")) return null;
  const url = new URL(path, "https://platform.invalid");
  const sku = url.searchParams.get("sku");
  if (
    url.pathname !== "/factory" ||
    url.hash ||
    !sku ||
    sku.length > 100 ||
    url.searchParams.get("step") !== "3" ||
    [...url.searchParams.keys()].some((k) => !["sku", "step"].includes(k))
  )
    return null;
  return `/factory?${new URLSearchParams({ sku, step: "3" })}`;
}
export function safeReturn(path: unknown) {
  const action = actionReturn(path);
  if (action) return action;
  const factory = factoryReturn(path);
  if (factory) return factory;
  if (typeof path === "string" && path.startsWith("/editor?")) {
    const url = new URL(path, "https://platform.invalid");
    const sku = url.searchParams.get("sku"),
      back = url.searchParams.get("return");
    if (
      url.pathname === "/editor" &&
      !url.hash &&
      (!sku || sku.length <= 100) &&
      (["images", "photo", "layout"].includes(
        url.searchParams.get("mode") ?? "",
      ) ||
        !url.searchParams.has("mode")) &&
      [...url.searchParams.keys()].every((k) =>
        ["sku", "return", "mode", "asset"].includes(k),
      ) &&
      (!url.searchParams.has("asset") ||
        (url.searchParams.get("asset")?.length ?? 0) <= 100) &&
      (!back || factoryReturn(back))
    )
      return url.pathname + url.search;
  }
  if (
    typeof path === "string" &&
    /^\/(products|tasks|supply|finance)\?/.test(path)
  ) {
    const url = new URL(path, "https://platform.invalid");
    const view = url.searchParams.get("view");
    const tabs: Record<string, string[]> = {
      "/products": ["registry"],
      "/tasks": ["list", "kanban", "calendar"],
      "/supply": ["replenishment", "stock", "suppliers"],
      "/finance": ["expenses"],
    };
    if (
      view &&
      /^[a-f0-9-]{32,36}$/i.test(view) &&
      !url.hash &&
      [...url.searchParams].every(
        ([key, value]) =>
          (key === "view" ||
            (key === "tab" && tabs[url.pathname]?.includes(value))) &&
          url.searchParams.getAll(key).length === 1,
      )
    )
      return url.pathname + url.search;
  }
  if (typeof path === "string" && path.startsWith("/autopilot?")) {
    const url = new URL(path, "https://platform.invalid");
    const identity = url.searchParams.get("action") ?? "";
    if (!url.hash && [...url.searchParams].length === 2 &&
        url.searchParams.get("tab") === "queue" && /^[A-Za-z0-9_:-]{1,100}$/.test(identity))
      return url.pathname + url.search;
  }
  if (typeof path === "string" && path.startsWith("/tasks?")) {
    const url = new URL(path, "https://platform.invalid");
    const valid: Record<string, (value: string) => boolean> = {
      task: (value) => /^[A-Za-z0-9_:-]{1,100}$/.test(value),
      view: (value) =>
        [
          "mine",
          "inbox",
          "today",
          "upcoming",
          "undated",
          "all",
          "team",
          "approvals_mine",
          "approvals_sent",
        ].includes(value),
      scope: (value) => ["mine", "team"].includes(value),
      overdue: (value) => ["true", "false"].includes(value),
      assignee_id: (value) => /^[A-Za-z0-9_:-]{1,100}$/.test(value),
    };
    if (
      !url.hash &&
      [...url.searchParams].every(
        ([key, value]) =>
          Object.hasOwn(valid, key) &&
          valid[key](value) &&
          url.searchParams.getAll(key).length === 1,
      )
    )
      return url.pathname + url.search;
    return "/home";
  }
  return typeof path === "string" &&
    /^\/(?:home|tasks|products|sales|insights|feedback|supply|finance|settings|new-products|team|autopilot|tables|reports|factory|editor|help)(?:\/[A-Za-z0-9_%:-]+)?$/.test(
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
  ai_job: [
    "health",
    "ai",
    "myday",
    "feedback",
    "factory",
    "editor",
    "insights",
  ],
  mp_action: [
    "health",
    "actions",
    "ads-search",
    "myday",
    "notifications",
    "feedback",
    "factory",
  ],
  notification: ["notifications", "myday"],
  sync_completed: [
    "health",
    "myday",
    "products",
    "sales",
    "ads-search",
    "insights",
    "finance",
    "feedback",
  ],
  table_changed: ["tables", "reports", "search"],
  snapshot_updated: ["myday", "finance", "products", "sales", "insights"],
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

export function effectiveRoles(user: { roles: string[]; effective_roles?: string[] }) {
  return user.effective_roles?.length ? user.effective_roles : user.roles;
}
