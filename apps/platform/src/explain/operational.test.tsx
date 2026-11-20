import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AttentionLabel } from "./AttentionLabel";
import { countRequest, snapshotPeriod } from "./operational";

describe("operational explanations", () => {
  it("keeps the screen selection and uses Moscow's calendar date", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-11-20T21:30:00Z"));
      const request = countRequest("tasks", { assignee_id: "person", overdue: true });
      expect(request).toEqual({
        source: "tasks", metric: "count", filters: { assignee_id: "person", overdue: true },
        period: { since: "2026-11-21", until: "2026-11-21" },
      });
      expect(snapshotPeriod()).toEqual(request.period);
    } finally {
      vi.useRealTimers();
    }
  });

  it("provides the rule and threshold to a reader of the compact status", () => {
    render(<AttentionLabel compact signal={{
      level: "critical", rule: "task_deadline", text: "Срок задачи истёк", actual: "2", threshold: "0",
    }} />);
    expect(screen.getByRole("img", { name: /Срок задачи истёк.*Порог 0.*Фактически 2/ })).toBeTruthy();
  });
});
