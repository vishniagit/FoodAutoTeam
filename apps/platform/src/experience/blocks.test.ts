import { describe, expect, it } from "vitest";
import {
  canReadPin,
  migrateLayouts,
  pinAddress,
  pinKey,
  togglePin,
  type PinnedBlock,
} from "./blocks";
import { layoutBlockDescription } from "./block-catalog";
import { blockDefaults } from "./model";
import type { Me } from "../shell/model";
const pin = (index = 0): PinnedBlock => ({
  block_id: `sales.trends.chart-${index}`,
  route: "/sales",
  tab: "trends",
  filters: {},
  added_at: "2026-11-17T12:00:00Z",
});
describe("personal pins", () => {
  it("pins, unpins, deduplicates, limits to 12 and leaves inputs unchanged", () => {
    const pins = [pin()];
    expect(togglePin(pins, pin())).toEqual([]);
    expect(togglePin(pins, pin(1))).toHaveLength(2);
    const full = Array.from({ length: 12 }, (_, i) => pin(i));
    expect(togglePin(full, pin(12))).toBe(full);
    expect(togglePin(full, pin(2))).toHaveLength(11);
    expect(pins).toHaveLength(1);
    expect(new Set(full.map(pinKey)).size).toBe(12);
    expect(pinKey({ ...pin(), added_at: "changed" })).toBe(pinKey(pin()));
    expect(pinAddress({ ...pin(), filters: { provider: "wb" } })).toBe(
      "/sales?provider=wb&tab=trends",
    );
  });
  it("checks current permissions before loading any source component", () => {
    const me = { permissions: ["sales.read", "catalog.read"] } as Me;
    expect(canReadPin(me, pin())).toBe(true);
    expect(canReadPin(me, { ...pin(), route: "/finance", tab: "pnl" })).toBe(
      false,
    );
    expect(canReadPin(me, { ...pin(), tab: "elasticity" })).toBe(false);
    expect(canReadPin(me, { ...pin(), route: "/supply", tab: "orders" })).toBe(
      false,
    );
    expect(canReadPin(me, { ...pin(), route: "/supply", tab: "stock" })).toBe(
      true,
    );
    expect(canReadPin({ ...me, permissions: [] }, pin())).toBe(false);
  });
  it("migrates only default tabs, preserves newer layouts and unknown preferences", () => {
    const legacy = {
      sales: { blocks: [blockDefaults("trend")] },
      "finance:pnl": { blocks: [] },
      future: { blocks: [] },
    };
    const next = migrateLayouts(legacy);
    expect(next["sales:overview"]).toEqual(legacy.sales);
    expect(next["sales:trends"]).toBeUndefined();
    expect(next.future).toBe(legacy.future);
    expect(migrateLayouts(next)).toEqual(next);
    expect(legacy).not.toHaveProperty("sales:overview");
    expect(layoutBlockDescription("sales:overview", "trend")?.id).toBe(
      "sales.trend",
    );
    expect(layoutBlockDescription("sales:trends", "chart")?.id).not.toBe(
      layoutBlockDescription("sales:ads", "chart")?.id,
    );
  });
});
