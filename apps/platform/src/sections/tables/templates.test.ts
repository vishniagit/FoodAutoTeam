import { expect, it } from "vitest";
import { columnTemplates, tableTemplates, templateConfig } from "./templates";
import cases from "./formula-cases.json";
import { display } from "./model";
for (const template of columnTemplates)
  it(`${template.title}: source, examples and acceptance persist in existing config`, () => {
    const config = templateConfig(
      template.id,
      "note",
      "Мой список",
      "а → б\nв → г",
      true,
    )!;
    expect(config.prompt).toContain("{note}");
    expect(config.prompt).toContain("Мой список");
    expect(config.example).toBe("а → б\nв → г");
    expect(config.auto_accept).toBe(true);
    expect(templateConfig(template.id, "note")?.auto_accept).toBe(false);
  });
it("rejects invalid references and defines unique ready-to-create table columns", () => {
  expect(templateConfig("unknown", "name")).toBeNull();
  expect(templateConfig("summary", "../bad")).toBeNull();
  expect(tableTemplates).toHaveLength(4);
  for (const table of tableTemplates) {
    expect(new Set(table.columns.map((c) => c.key)).size).toBe(
      table.columns.length,
    );
    expect(table.columns.length).toBeGreaterThanOrEqual(4);
  }
});
// There is one evaluator, on the server. The same corpus is executed by pytest;
// the grid preserves its values rather than recalculating dates/text in JS.
for (const item of cases)
  it(`server formula cell: ${item.expression}`, () => {
    if (item.error)
      expect(
        display(
          { type: "formula" },
          "#ОШИБКА: проверьте формулу и исходные значения",
        ),
      ).toContain("#ОШИБКА");
    else
      expect(display({ type: "formula" }, item.expected)).toBe(
        item.expected == null || item.expected === ""
          ? "—"
          : String(item.expected),
      );
  });
