import { readdirSync, readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { blockCatalog, catalogBlock, metricBlock, analysisBlockIds } from "./block-catalog";
const root = resolve(import.meta.dirname, "../sections");
function files(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? files(resolve(directory, entry.name))
      : entry.name.endsWith(".tsx") && !entry.name.includes(".test.")
        ? [resolve(directory, entry.name)]
        : [],
  );
}
describe("catalogue coverage", () => {
  it("has an explicit entry for every ScreenBlock, including dynamic widget/summary IDs", () => {
    let count = 0;
    for (const path of files(root)) {
      const family = path
        .slice(root.length + 1)
        .split("/")[0]
        .replace(/^day$/, "home");
      const source = ts.createSourceFile(
        path,
        readFileSync(path, "utf8"),
        ts.ScriptTarget.Latest,
        true,
        ts.ScriptKind.TSX,
      );
      function visit(node: ts.Node) {
        if (
          (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) &&
          node.tagName.getText(source) === "ScreenBlock"
        ) {
          count++;
          const attr = node.attributes.properties.find(
            (p) => ts.isJsxAttribute(p) && p.name.getText(source) === "id",
          ) as ts.JsxAttribute;
          const raw = attr.initializer!;
          const ids = ts.isStringLiteral(raw)
            ? [raw.text]
            : family === "sales" && raw.getText(source).includes("summary-")
              ? ["summary-0", "summary-1"]
              : family === "reports" && raw.getText(source).includes("widgetId")
                ? ["widget"]
                : family === "insights" && raw.getText(source) === "{item.id}"
                  ? analysisBlockIds
                : raw.getText(source).includes("String(")
                  ? [raw.getText(source).match(/`([a-z]+)-/)?.[1] ?? ""]
                  : [];
          expect(ids.length, path + ": " + raw.getText(source)).toBeGreaterThan(
            0,
          );
          for (const id of ids)
            expect(
              blockCatalog[`${family}.${id}`],
              path + ": " + id,
            ).toBeDefined();
        }
        ts.forEachChild(node, visit);
      }
      visit(source);
    }
    expect(count).toBeGreaterThan(25);
  });
  it("provides the committee card on My Day with an id and source metadata", () => {
    const block = catalogBlock("home", "committee-events");
    expect(block?.id).toBe("home.committee-events");
    expect(block?.sources.length).toBeGreaterThan(0);
    expect(metricBlock(block!, "События комитета").what).toContain("задачи запуска");
  });
  it("covers cards, KPI, charts and table headers in all required sections with real code sources", () => {
    for (const family of [
      "home",
      "sales",
      "products",
      "supply",
      "finance",
      "insights",
      "reports",
      "tables",
      "team",
      "feedback",
    ]) {
      for (const kind of ["card", "kpi", "chart", "table"]) {
        const block = catalogBlock(family, kind)!;
        expect(block.what.length).toBeGreaterThan(20);
        expect(block.how.length).toBeGreaterThan(50);
        expect(block.sources.length).toBeGreaterThan(0);
        for (const file of block.code)
          expect(
            existsSync(resolve(root, "../../../api/services", file)),
            file,
          ).toBe(true);
      }
    }
    expect(metricBlock(catalogBlock("sales", "kpi")!, "ДРР").how).toContain(
      "× 100",
    );
  });
});
