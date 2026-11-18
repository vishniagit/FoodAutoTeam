import { describe, expect, it } from "vitest";
import { filterPeople, monday, references, type Person } from "./model";
import { eventKeys, objectPath } from "../../shell/model";

const people: Person[] = [
  {
    awaiting_decision: 0,
    done_7d: 0,
    id: "one",
    name: "Анна",
    version: 1,
    can_assign_roles: false,
    effective_roles: [],
    roles: ["designer"],
    role_names: ["Дизайнер"],
    responsibilities: ["контент карточек"],
    active: true,
    is_self: false,
    linked: true,
    open_tasks: 2,
    overdue: 1,
    weeks: [],
  },
  {
    awaiting_decision: 0,
    done_7d: 0,
    id: "two",
    name: "Борис",
    version: 1,
    can_assign_roles: false,
    effective_roles: [],
    roles: ["head"],
    role_names: ["Руководитель"],
    responsibilities: ["команду и доступ"],
    active: true,
    is_self: true,
    linked: true,
    open_tasks: 0,
    overdue: 0,
    weeks: [],
  },
];
describe("team navigation and filtering", () => {
  it("searches names, Russian roles and responsibility areas without mutation", () => {
    expect(filterPeople(people, " ДИЗАЙНЕР ").map((p) => p.id)).toEqual([
      "one",
    ]);
    expect(filterPeople(people, "борис").map((p) => p.id)).toEqual(["two"]);
    expect(filterPeople(people, "карточек").map((p) => p.id)).toEqual(["one"]);
    expect(filterPeople(people, "несуществующий")).toEqual([]);
    expect(people).toHaveLength(2);
  });
  it("normalizes Sunday, Monday and year boundaries to the start of a week", () => {
    expect(monday("2026-11-15")).toBe("2026-11-09");
    expect(monday("2026-11-16")).toBe("2026-11-16");
    expect(monday("2027-01-01")).toBe("2026-12-28");
  });
  it("recognizes only internal typed references and keeps external HTML inert", () => {
    const text =
      "@[Анна](employee:one) [Проверка](/tasks/task) [Товар](/products/sku) [Внешняя](https://example.com) <script>";
    expect(references(text).map((r) => [r.kind, r.id, r.label])).toEqual([
      ["employee", "one", "Анна"],
      ["task", "task", "Проверка"],
      ["product", "sku", "Товар"],
    ]);
    expect(
      references("[Взлом](javascript:alert) [Путь](/tasks/../secret)"),
    ).toEqual([]);
  });
  it("opens knowledge documents in the team section and invalidates from the shell feed", () => {
    expect(objectPath({ kind: "knowledge", id: "doc" })).toBe("/team/doc");
    expect(eventKeys.chat_changed).toContain("team");
    expect(eventKeys.discussion_changed).toContain("team");
    expect(eventKeys.task_changed).toContain("team");
  });
});
