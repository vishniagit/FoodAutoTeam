import type { Attention } from "../../explain/model";
import type { components } from "../../api/schema";
import type { Choice, Field } from "./data";
export type RuleInput =
  components["schemas"]["apps__api__domains__platform_v3__automations__AutomationInput"];
export type Condition = NonNullable<RuleInput["conditions"]>[number];
export type Action = RuleInput["actions"][number];
export type Rule = RuleInput & {
  id: string;
  version: number;
  run_count: number;
  last_run_at: string | null;
  last_error: string | null;
};
export type TriggerField = Choice & {
  type: "text" | "number" | "role" | "status";
};
export type Trigger = Choice & { fields: TriggerField[] };
export type Catalog = {
  items: Rule[];
  triggers: Trigger[];
  operators: Choice[];
  actions: Choice[];
  roles: Choice[];
  event_role?: Choice;
  statuses: Choice[];
};
export type Trial = {
  checked: number;
  matched: number;
  examples: { at: string; fields: Record<string, string | number | boolean> }[];
};
export type Runs = {
  items: {
    event_key: string;
    attention?: Attention | null;
    status: "done" | "failed";
    detail: Record<string, unknown> | string;
    at: string;
  }[];
};
export const automationKey = ["platform", "automations"] as const;
export function eventEntity(trigger: string) {
  return trigger.startsWith("task.")
    ? "task"
    : trigger.startsWith("product.")
      ? "product"
      : undefined;
}
export function availableFields(fields: Field[], draft: RuleInput) {
  const entity = eventEntity(draft.trigger);
  const scope = draft.conditions?.find(
    (c) => c.field === "type_code" && c.op === "eq",
  )?.value;
  return fields.filter(
    (f) => f.active && f.entity === entity && (!f.scope || f.scope === scope),
  );
}
export function valueValid(field: Field, value: Action["value"]) {
  if (value == null || value === "") return true;
  switch (field.type) {
    case "bool":
      return typeof value === "boolean";
    case "number":
      return (
        typeof value === "string" &&
        value.trim() !== "" &&
        Number.isFinite(Number(value.replaceAll(" ", "").replace(",", "."))) &&
        Math.abs(Number(value.replaceAll(" ", "").replace(",", "."))) < 1e12
      );
    case "url":
      return (
        typeof value === "string" &&
        value.length <= 500 &&
        /^https?:\/\/\S+$/.test(value)
      );
    case "date":
      return (
        typeof value === "string" &&
        /^\d{4}-\d{2}-\d{2}$/.test(value) &&
        !Number.isNaN(Date.parse(value)) &&
        new Date(value).toISOString().slice(0, 10) === value
      );
    case "select":
      return typeof value === "string" && !!field.options?.includes(value);
    default:
      return typeof value === "string" && value.length <= 500;
  }
}
export function validRule(draft: RuleInput, catalog: Catalog, fields: Field[]) {
  const trigger = catalog.triggers.find((t) => t.id === draft.trigger);
  if (
    !draft.name.trim() ||
    draft.name.length > 120 ||
    !trigger ||
    (draft.conditions?.length ?? 0) > 10 ||
    !draft.actions.length ||
    draft.actions.length > 5
  )
    return false;
  for (const c of draft.conditions ?? []) {
    const field = trigger.fields.find((f) => f.id === c.field);
    if (!field || !catalog.operators.some((op) => op.id === c.op)) return false;
    if (["empty", "not_empty"].includes(c.op)) continue;
    if (!c.value?.trim() || c.value.length > 200) return false;
    if (
      (field.type === "number" || ["gt", "lt"].includes(c.op)) &&
      !Number.isFinite(Number(c.value.replace(",", ".")))
    )
      return false;
    if (field.type === "role" && !catalog.roles.some((r) => r.id === c.value))
      return false;
    if (
      field.type === "status" &&
      !catalog.statuses.some((r) => r.id === c.value)
    )
      return false;
  }
  const allowed = availableFields(fields, draft);
  return draft.actions.every((action) => {
    if (action.type === "create_task")
      return (
        !!action.title?.trim() &&
        action.title.length <= 200 &&
        catalog.roles.some((r) => r.id === action.role) &&
        (action.due_days == null ||
          (Number.isInteger(action.due_days) &&
            action.due_days >= 0 &&
            action.due_days <= 60))
      );
    if (action.type === "notify")
      return (
        !!action.text?.trim() &&
        action.text.length <= 250 &&
        !!action.roles?.length &&
        action.roles.length <= 10 &&
        action.roles.every(
          (role) =>
            catalog.roles.some((r) => r.id === role) ||
            (trigger.fields.some((field) => field.id === "role") &&
              role === catalog.event_role?.id),
        )
      );
    const field = allowed.find((f) => f.key === action.field_key);
    return (
      action.type === "set_field" && !!field && valueValid(field, action.value)
    );
  });
}
export function cleanRule(draft: RuleInput): RuleInput {
  return {
    ...draft,
    name: draft.name.trim(),
    conditions: draft.conditions?.map((c) => ({
      ...c,
      value: ["empty", "not_empty"].includes(c.op)
        ? null
        : ["gt", "lt"].includes(c.op)
          ? c.value?.replace(",", ".")
          : c.value,
    })),
    actions: draft.actions.map((action) =>
      action.type === "set_field" && typeof action.value === "string"
        ? { ...action, value: action.value.trim() }
        : action,
    ),
  };
}
export function exampleRule(index: number): RuleInput {
  const conditions: Condition[][] = [
    [{ field: "priority", op: "eq", value: "high" }],
    [{ field: "reason", op: "eq", value: "season" }],
    [{ field: "to_status", op: "eq", value: "done" }],
  ];
  return {
    name: "",
    trigger: ["task.created", "product.paused", "task.status"][index],
    active: true,
    conditions: conditions[index],
    actions:
      index === 1
        ? [
            {
              type: "create_task",
              title: "Вывезти остаток: {name}",
              role: "logistician",
              priority: "normal",
            },
          ]
        : [
            {
              type: "notify",
              roles: index === 0 ? ["head"] : ["$role"],
              text:
                index === 0
                  ? "Срочная задача: {title}"
                  : "Задача выполнена: {title}",
            },
          ],
  };
}
export function newAction(type: Action["type"], role: string): Action {
  return type === "notify"
    ? { type, roles: [], text: "" }
    : type === "create_task"
      ? {
          type,
          title: "",
          role,
          priority: "normal",
          due_days: null,
          type_code: null,
        }
      : { type, field_key: "", value: null };
}
