import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ExplainContext } from "./context";
import { ExplainValue } from "./ExplainValue";
import { back, monthPeriod, step, visibleFormula, type ExplainRequest } from "./model";

it("keeps the original context and moves back through selected dimensions", () => {
  const path = step(step([], "provider", "wb"), "category", null);
  expect(path).toEqual([{ dimension: "provider", key: "wb" }, { dimension: "category", key: null }]);
  expect(back(path)).toEqual([{ dimension: "provider", key: "wb" }]);
  expect(back(path, 0)).toEqual([]);
  expect(monthPeriod("2024-02")).toEqual({ since: "2024-02-01", until: "2024-02-29" });
});

it("hides formula amounts for a restricted value", () => {
  expect(visibleFormula({
    label: "Выручка", unit: "₽", value: null, hidden: true, period: monthPeriod("2026-10"),
    formula: [{ label: "Выручка", value: "125.50", operator: "+" }],
  })).toEqual([]);
});

it("opens the requested explanation and labels the attention warning", () => {
  const show = vi.fn();
  const request: ExplainRequest = { source: "pnl", metric: "net_profit", period: monthPeriod("2026-10") };
  render(<ExplainContext.Provider value={show}>
    <ExplainValue request={request} attention={{
      level: "critical", rule: "profit", threshold: "0", actual: "-10", text: "Убыток",
    }}>−10 ₽</ExplainValue>
  </ExplainContext.Provider>);
  const button = screen.getByRole("button", { name: "−10 ₽" });
  expect(button.title).toBe("Почему так");
  fireEvent.click(button);
  expect(show).toHaveBeenCalledWith(request);
  expect(screen.getByText("Критично").closest("[data-attention]")?.getAttribute("title")).toContain("Фактически");
});
