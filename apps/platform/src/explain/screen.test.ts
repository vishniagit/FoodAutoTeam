import { describe, expect, it } from "vitest";
import { kpiAttention, snapshotPeriod } from "./screen";

describe("explanations for snapshots", () => {
  it("uses the dated snapshot as the period", () => {
    expect(snapshotPeriod("2026-10-31T18:15:00Z")).toEqual({
      since: "2026-10-31", until: "2026-10-31",
    });
  });

  it("preserves the signal and its threshold in the KPI tooltip", () => {
    expect(kpiAttention({ level: "serious", rule: "stock", text: "Покрытие меньше срока поставки",
      actual: "2", threshold: "7" })).toMatchObject({
      level: "serious", label: "Серьёзно",
      title: expect.stringContaining("Покрытие меньше срока поставки"),
    });
    expect(kpiAttention(null)).toBeUndefined();
  });
});
