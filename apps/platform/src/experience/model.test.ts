import { describe, expect, it } from "vitest";
import {
  blockDefaults,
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
    expect(blocks.map((b) => b.id)).toEqual(["tasks", "summary", "content"]);
    expect(blocks[0].hidden).toBe(true);
    expect(moveBlock(blocks, "content", -20).map((b) => b.id)).toEqual([
      "content",
      "tasks",
      "summary",
    ]);
    expect(moveBlock(blocks, "tasks", 999).at(-1)?.id).toBe("tasks");
    expect(saved).toHaveLength(3);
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
    expect(guides).toHaveLength(15);
    for (const guide of guides) {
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
