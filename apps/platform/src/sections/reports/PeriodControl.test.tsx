import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useState } from "react";
import PeriodControl from "./PeriodControl";
import type { Period } from "./period-model";
afterEach(cleanup);
it("reflects an example or cancellation replacing custom dates with a rule", () => {
  const change = vi.fn();
  const view = render(
    <PeriodControl
      label="Период"
      value={{ since: "2000-01-01", until: "2000-01-02" }}
      onChange={change}
    />,
  );
  expect(screen.getByLabelText("С даты")).toBeTruthy();
  view.rerender(
    <PeriodControl
      label="Период"
      value={{
        since: "2026-10-17",
        until: "2026-11-15",
        relative: "last_30_days",
      }}
      onChange={change}
    />,
  );
  expect(
    screen.getByRole("combobox", { name: "Правило периода" }).textContent,
  ).toContain("30 дней");
  expect(screen.queryByLabelText("С даты")).toBeNull();
});
it("switches a rule to explicit dates without retaining the rule", () => {
  const change = vi.fn();
  function Fixture() {
    const [value, setValue] = useState<Period | null>({
      since: "2026-10-17",
      until: "2026-11-15",
      relative: "last_30_days",
    });
    return (
      <PeriodControl
        label="Период"
        value={value}
        onChange={(next) => {
          change(next);
          setValue(next);
        }}
      />
    );
  }
  render(<Fixture />);
  fireEvent.click(screen.getByRole("combobox", { name: "Правило периода" }));
  fireEvent.click(screen.getByRole("option", { name: "Свои даты" }));
  fireEvent.change(screen.getByLabelText("С даты"), {
    target: { value: "2026-10-01" },
  });
  expect(change.mock.lastCall?.[0]).toMatchObject({ since: "2026-10-01" });
  expect(change.mock.lastCall?.[0]).not.toHaveProperty("relative");
  fireEvent.click(screen.getByRole("combobox", { name: "Правило периода" }));
  fireEvent.click(screen.getByRole("option", { name: "7 дней" }));
  expect(change.mock.lastCall?.[0].relative).toBe("last_7_days");
  expect(screen.queryByLabelText("С даты")).toBeNull();
});
