import { describe, expect, it } from "vitest";
import {
  availableFields,
  cleanRule,
  exampleRule,
  validRule,
  valueValid,
  type Catalog,
  type RuleInput,
} from "./model";
import {
  fieldsForType,
  stageGroups,
  typeDefaults,
  type CompanyType,
  type Field,
} from "./data";
import type { Task } from "../tasks/model";
const catalog: Catalog = {
  items: [],
  triggers: [
    {
      id: "task.created",
      label: "Создана задача",
      fields: [
        { id: "role", label: "Роль", type: "role" },
        { id: "priority", label: "Приоритет", type: "text" },
        { id: "type_code", label: "Тип", type: "text" },
      ],
    },
  ],
  roles: [{ id: "head", label: "Руководитель" }],
  event_role: { id: "$role", label: "Роль задачи из события" },
  statuses: [{ id: "done", label: "Выполнена" }],
  operators: ["eq", "gt", "empty", "not_empty"].map((id) => ({
    id,
    label: id,
  })),
  actions: [],
};
const type: CompanyType = {
  code: "c_launch",
  name: "Акция",
  role: "head",
  priority: "high",
  due_days: 3,
  stages: ["Подготовка", "Итоги"],
  checklist: ["Проверить цены"],
  active: true,
  version: 1,
  custom: true,
};
const field: Field = {
  id: "f1",
  key: "budget",
  label: "Бюджет",
  entity: "task",
  type: "number",
  scope: "c_launch",
  active: true,
  version: 1,
  required: false,
};
const valid = (): RuleInput => ({ ...exampleRule(0), name: "Срочное" });
describe("K10: правила, типы и область полей", () => {
  it("подставляет роль, приоритет и календарный срок типа, включая 0 дней", () => {
    expect(typeDefaults(type, "2026-11-29")).toEqual({
      role: "head",
      priority: "high",
      due_on: "2026-12-02",
    });
    expect(typeDefaults({ ...type, due_days: 0 }, "2026-11-29").due_on).toBe(
      "2026-11-29",
    );
    expect(typeDefaults({ ...type, due_days: null }).due_on).toBe("");
  });
  it("сохраняет пустые этапы доски и старый этап после изменения типа", () => {
    const tasks = [
      { id: "1", stage: "Старый" },
      { id: "2", stage: "Подготовка" },
    ] as Task[];
    expect(
      stageGroups(tasks, type).map((g) => [g.key, g.items.length]),
    ).toEqual([
      ["Подготовка", 1],
      ["Итоги", 0],
      ["Старый", 1],
    ]);
  });
  it("показывает общие поля и только поля выбранного типа", () => {
    const common = { ...field, key: "common", scope: null },
      other = { ...field, key: "other", scope: "c_other" };
    expect(
      fieldsForType([common, field, other], type.code).map((f) => f.key),
    ).toEqual(["common", "budget"]);
    expect(fieldsForType([common, field], null).map((f) => f.key)).toEqual([
      "common",
    ]);
  });
  it("проверяет условия, роли, обязательные действия и лимиты", () => {
    expect(validRule(valid(), catalog, [])).toBe(true);
    for (const patch of [
      { name: " " },
      { trigger: "missing" },
      { actions: [] },
      { actions: Array(6).fill(valid().actions[0]) },
      { conditions: Array(11).fill(valid().conditions![0]) },
      { conditions: [{ field: "missing", op: "eq", value: "1" }] },
      { conditions: [{ field: "role", op: "eq", value: "missing" }] },
      { conditions: [{ field: "priority", op: "gt", value: "no" }] },
      { actions: [{ type: "notify", roles: [], text: "x" }] },
      {
        actions: [
          { type: "create_task", title: "x", role: "head", due_days: 61 },
        ],
      },
    ] as Partial<RuleInput>[])
      expect(
        validRule({ ...valid(), ...patch }, catalog, []),
        JSON.stringify(patch),
      ).toBe(false);
  });
  it("для empty/not_empty не требует значения и не отправляет старое", () => {
    for (const op of ["empty", "not_empty"] as const) {
      const rule = {
        ...valid(),
        conditions: [{ field: "role", op, value: "stale" }],
      };
      expect(validRule(rule, catalog, [])).toBe(true);
      expect(cleanRule(rule).conditions![0].value).toBeNull();
    }
  });
  it("не предлагает чужую область поля и проверяет тип значения", () => {
    const rule: RuleInput = {
      ...valid(),
      conditions: [{ field: "type_code", op: "eq", value: "c_launch" }],
      actions: [{ type: "set_field", field_key: "budget", value: "250,5" }],
    };
    expect(availableFields([field], rule)).toEqual([field]);
    expect(validRule(rule, catalog, [field])).toBe(true);
    expect(validRule({ ...rule, conditions: [] }, catalog, [field])).toBe(
      false,
    );
    for (const value of ["abc", "Infinity", "1000000000000"])
      expect(valueValid(field, value)).toBe(false);
    expect(valueValid({ ...field, type: "bool" }, "true")).toBe(false);
    expect(valueValid({ ...field, type: "url" }, "javascript:alert(1)")).toBe(
      false,
    );
    expect(valueValid({ ...field, type: "date" }, "2026-02-30")).toBe(false);
  });
  it("уведомляет роль задачи из события в третьем примере", () =>
    expect(exampleRule(2).actions[0].roles).toEqual(["$role"]));
});

it("accepts the event task role only for task notifications", () => {
  const draft = valid();
  draft.actions = [
    { type: "notify", roles: ["$role"], text: "Выполнена: {title}" },
  ];
  expect(validRule(draft, catalog, [])).toBe(true);
  const productCatalog = {
    ...catalog,
    triggers: [
      ...catalog.triggers,
      { id: "product.paused", label: "На паузе", fields: [] },
    ],
  };
  expect(
    validRule(
      { ...draft, trigger: "product.paused", conditions: [] },
      productCatalog,
      [],
    ),
  ).toBe(false);
});
