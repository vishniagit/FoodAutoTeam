import { describe, expect, it } from "vitest";
import { isAdmin, parseObject, toggleValue, fileBase64 } from "./p18-model";
import { objectPath } from "../../shell/model";

describe("P18: права, формы и переходы поиска", () => {
  it("требует роль администратора и разрешение ядра", () => {
    expect(isAdmin({ roles: ["admin"], permissions: ["team.write"] })).toBe(
      true,
    );
    expect(isAdmin({ roles: ["head"], permissions: ["team.write"] })).toBe(
      false,
    );
    expect(isAdmin({ roles: ["admin"], permissions: [] })).toBe(false);
  });
  it("меняет только выбранное право и не дублирует получателей", () => {
    expect(toggleValue(["head"], "designer", true)).toEqual([
      "head",
      "designer",
    ]);
    expect(toggleValue(["head"], "head", true)).toEqual(["head"]);
    expect(toggleValue(["head", "designer"], "head", false)).toEqual([
      "designer",
    ]);
  });
  it("не принимает JSON-массив или null вместо схемы промпта", () => {
    expect(parseObject('{"type":"object"}')).toEqual({ type: "object" });
    for (const value of ["[]", "null", '"text"', "{"])
      expect(() => parseObject(value)).toThrow();
  });
  it("открывает конкретного поставщика и заказ в соответствующем реестре", () => {
    expect(objectPath({ kind: "supplier", id: "one" })).toBe(
      "/supply?tab=suppliers&selected=one",
    );
    expect(objectPath({ kind: "purchase_order", id: "two" })).toBe(
      "/supply?tab=orders&selected=two",
    );
    expect(objectPath({ kind: "knowledge", id: "doc" })).toBe("/team/doc");
  });
  it("кодирует исходный файл без изменения кириллицы", async () => {
    const file = new File(["Остатки 1С"], "onec.txt");
    const encoded = await fileBase64(file);
    expect(
      new TextDecoder().decode(
        Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0)),
      ),
    ).toBe("Остатки 1С");
  });
});
