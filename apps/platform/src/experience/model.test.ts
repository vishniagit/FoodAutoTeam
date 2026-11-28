import { describe, expect, it } from "vitest";
import {
  blockDefaults,
  packRows,
  reconcileBlocks,
  moveBlock,
  internalPath,
  drillPath,
} from "./model";
import { guides, permittedGuides, searchGuides } from "../help/content";
describe("personal screen layouts", () => {
  it("retains order and hidden state, admits new blocks and discards removed or forbidden blocks", () => {
    const saved = [
      { ...blockDefaults("tasks"), hidden: true },
      blockDefaults("finance"),
      blockDefaults("tasks"),
    ];
    const blocks = reconcileBlocks(["summary", "tasks", "content"], saved);
    // H17: a block missing from the saved layout takes its default position.
    expect(blocks.map((b) => b.id)).toEqual(["summary", "tasks", "content"]);
    expect(blocks[1].hidden).toBe(true);
    expect(moveBlock(blocks, "content", -20).map((b) => b.id)).toEqual([
      "content",
      "summary",
      "tasks",
    ]);
    expect(moveBlock(blocks, "tasks", 999).at(-1)?.id).toBe("tasks");
    expect(saved).toHaveLength(3);
  });
  it("keeps a saved home layout and inserts new top blocks at their default place", () => {
    // A layout saved before H17: only the P23 blocks, in the user's order and widths.
    const saved = [
      { ...blockDefaults("tasks"), width: "half" as const },
      { ...blockDefaults("summary"), collapsed: true },
      { ...blockDefaults("trend"), width: "third" as const },
      { ...blockDefaults("removed"), hidden: true },
    ];
    const ids = ["ask", "ai-summary", "anomalies", "summary", "tasks", "approvals", "trend", "pnl"];
    const blocks = reconcileBlocks(ids, saved);
    expect(blocks.map((b) => b.id)).toEqual([
      "ask",
      "ai-summary",
      "anomalies",
      "tasks",
      "approvals",
      "summary",
      "trend",
      "pnl",
    ]);
    // Saved preferences survive untouched; new blocks get defaults.
    expect(blocks.find((b) => b.id === "tasks")?.width).toBe("half");
    expect(blocks.find((b) => b.id === "summary")?.collapsed).toBe(true);
    expect(blocks.find((b) => b.id === "trend")?.width).toBe("third");
    expect(blocks.find((b) => b.id === "ask")).toEqual(blockDefaults("ask"));
    expect(reconcileBlocks(ids, []).map((b) => b.id)).toEqual(ids);
  });
  it("packs S/M/L/Full spans into full rows and stacks unbalanced blocks", () => {
    const { spans, rows } = packRows([
      { id: "summary", span: 4 },
      { id: "anomalies", span: 8 },
      { id: "tasks", span: 6 },
      { id: "approvals", span: 6, stacked: true },
      { id: "trend", span: 6 },
      { id: "movers", span: 4 },
    ]);
    expect(rows).toEqual([
      ["summary", "anomalies"],
      ["tasks"],
      ["approvals"],
      ["trend", "movers"],
    ]);
    // A row never ends with an empty tail: the last block grows to the end.
    expect(spans).toEqual({
      summary: 4,
      anomalies: 8,
      tasks: 12,
      approvals: 12,
      trend: 6,
      movers: 6,
    });
  });
  it("never constructs an external or executable drill destination", () => {
    for (const value of [
      "//other.example",
      "https://other.example",
      "javascript:alert(1)",
      "/\\evil",
      "/products-evil",
    ])
      expect(internalPath(value)).toBe("/home");
    expect(
      drillPath("/sales", {
        period: "2026-10-01:2026-10-31",
        provider: "wb",
        unused: undefined,
      }),
    ).toBe("/sales?period=2026-10-01%3A2026-10-31&provider=wb");
  });
});
describe("help is checked against the current role's actual sections", () => {
  it("covers all live sections with short actionable instructions and searches their content", () => {
    expect(guides).toHaveLength(21);
    for (const guide of guides.filter((entry) => entry.steps.length)) {
      expect(guide.steps.length).toBeGreaterThanOrEqual(3);
      expect(guide.steps.length).toBeLessThanOrEqual(7);
      for (const step of guide.steps) {
        expect(internalPath(step.path)).toBe(step.path);
        expect(step.selector).toBeTruthy();
      }
    }
    expect(
      searchGuides(guides, "сопоставление").some((g) => g.id === "products"),
    ).toBe(true);
    expect(
      searchGuides(guides, "", "designer").some((g) => g.id === "finance"),
    ).toBe(false);
    const permitted = permittedGuides(
      ["home", "tasks", "products"],
      ["design.read"],
    );
    expect(permitted.map((g) => g.id)).toContain("editor");
    expect(permitted.map((g) => g.id)).not.toContain("finance");
  });
});
