import { describe, expect, it } from "vitest";
import { accessLevel, changeLevel, overrides } from "./roles-model";
import { availableTabs } from "./model";
const finance = {
  key: "finance",
  label: "Финансы",
  read: "finance.read",
  write: "finance.write",
};
describe("Редактор ролей", () => {
  it("переключает чтение и запись, сохраняя дополнительные права", () => {
    const next = changeLevel(
      ["tasks.approve", "finance.write"],
      finance,
      "read",
    );
    expect(next).toEqual(["finance.read", "tasks.approve"]);
    expect(accessLevel(next, finance)).toBe("read");
    expect(accessLevel(changeLevel(next, finance, "none"), finance)).toBe(
      "none",
    );
    expect(changeLevel([], finance, "write")).toEqual([
      "finance.read",
      "finance.write",
    ]);
  });
  it("считает минимальные grants и denies относительно стандарта", () => {
    expect(
      overrides(
        ["finance.read", "finance.write"],
        ["finance.read", "tasks.approve"],
      ),
    ).toEqual({ grants: ["tasks.approve"], denies: ["finance.write"] });
  });
  it("показывает свои роли на основе head и скрывает редактор у менеджера", () => {
    expect(
      availableTabs({
        roles: ["custom_assistant"],
        effective_roles: ["head"],
        permissions: ["team.read"],
      }),
    ).toContain("roles");
    expect(
      availableTabs({
        roles: ["marketplace_manager"],
        permissions: ["team.read", "team.write"],
      }),
    ).not.toContain("roles");
  });
});
