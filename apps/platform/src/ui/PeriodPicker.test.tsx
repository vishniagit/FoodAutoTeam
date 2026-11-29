import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PeriodPicker, {
  parseRussianDate,
  validPeriodRange,
} from "./PeriodPicker";
import { periodCopy as t } from "./period-copy";
afterEach(cleanup);

describe("Russian periods", () => {
  it("rejects rollover dates, reversed periods and ranges longer than 366 days", () => {
    expect(parseRussianDate("29.02.2024")).toBe("2024-02-29");
    expect(parseRussianDate("29.02.2026")).toBeNull();
    expect(parseRussianDate("2026-10-01")).toBeNull();
    expect(validPeriodRange("2024-01-01", "2024-12-31")).toBe(true);
    expect(validPeriodRange("2024-01-01", "2025-01-01")).toBe(false);
    expect(validPeriodRange("2026-10-07", "2026-10-01")).toBe(false);
  });
  it("keeps keyboard focus and blocks submission of invalid/future dates", () => {
    function Date() {
      const [value, setValue] = useState("2026-10-01");
      return (
        <form>
          <PeriodPicker
            mode="date"
            name="due"
            label="Срок"
            value={value}
            onChange={setValue}
            max="2026-11-15"
            required
          />
        </form>
      );
    }
    render(<Date />);
    const input = screen.getByRole("textbox", {
      name: "Срок",
    }) as HTMLInputElement;
    input.focus();
    fireEvent.change(input, { target: { value: "01.11.2026" } });
    expect(document.activeElement).toBe(input);
    expect(new FormData(input.form!).get("due")).toBe("2026-11-01");
    fireEvent.change(input, { target: { value: "31.11.2026" } });
    expect(input.checkValidity()).toBe(false);
    expect(new FormData(input.form!).get("due")).toBe("");
    fireEvent.change(input, { target: { value: "16.11.2026" } });
    expect(input.checkValidity()).toBe(false);
  });
  it("selects months from the keyboard, including a year boundary, and restores focus", () => {
    const change = vi.fn();
    render(
      <PeriodPicker
        mode="month"
        label="Месяц"
        value="2026-12"
        onChange={change}
      />,
    );
    const trigger = screen.getByRole("button", { name: "Месяц: Декабрь 2026" });
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.keyDown(screen.getByRole("button", { name: "Декабрь 2026" }), {
      key: "ArrowRight",
    });
    const january = screen.getByRole("button", { name: "Январь 2027" });
    expect(document.activeElement).toBe(january);
    fireEvent.click(january);
    expect(change).toHaveBeenCalledWith("2027-01");
  });
  it("selects only one to three distinct months immediately", () => {
    function Months() {
      const [value, setValue] = useState(["2026-09", "2026-10"]);
      return (
        <>
          <PeriodPicker
            mode="months"
            label="Месяцы"
            value={value}
            onChange={setValue}
          />
          <output>{value.join(",")}</output>
        </>
      );
    }
    render(<Months />);
    fireEvent.click(screen.getByRole("button", { name: /Месяцы:/ }));
    fireEvent.click(screen.getByRole("button", { name: "Август 2026" }));
    fireEvent.click(screen.getByRole("button", { name: "Июль 2026" }));
    expect(screen.getByRole("status").textContent).toBe(
      "2026-08,2026-09,2026-10",
    );
    for (const name of ["Август 2026", "Сентябрь 2026", "Октябрь 2026"])
      fireEvent.click(screen.getByRole("button", { name }));
    expect(screen.getByRole("status").textContent).toBe("2026-10");
  });
  it("applies a valid range and quick periods immediately; never publishes invalid dates", () => {
    const change = vi.fn();
    render(
      <PeriodPicker
        mode="period"
        label="Период"
        value="30d"
        onChange={change}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Период:/ }));
    fireEvent.click(screen.getByRole("button", { name: t.range }));
    fireEvent.change(screen.getByRole("textbox", { name: t.since }), {
      target: { value: "01.10.2026" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: t.until }), {
      target: { value: "07.10.2026" },
    });
    expect(change).toHaveBeenLastCalledWith("2026-10-01:2026-10-07");
    change.mockClear();
    fireEvent.change(screen.getByRole("textbox", { name: t.since }), {
      target: { value: "01.11.2026" },
    });
    expect(change).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toBe(t.invalidRange);
    fireEvent.click(
      screen.getByRole("button", { name: "7 дней" }),
    );
    expect(change).toHaveBeenCalledWith("7d");
  });
  it("limits commercial signals to 31 completed days", () => {
    const change = vi.fn();
    render(<PeriodPicker mode="period" label="Период" value="2026-10" onChange={change}
      maxDays={31} max="2026-11-28" />);
    fireEvent.click(screen.getByRole("button", { name: /Период:/ }));
    expect(screen.queryByRole("button", { name: "90 дней" })).toBeNull();
    expect(screen.getByRole("button", { name: "Ноябрь 2026" })).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: t.range }));
    fireEvent.change(screen.getByRole("textbox", { name: t.since }), { target: { value: "01.10.2026" } });
    fireEvent.change(screen.getByRole("textbox", { name: t.until }), { target: { value: "01.11.2026" } });
    expect(change).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole("textbox", { name: t.until }), { target: { value: "31.10.2026" } });
    expect(change).toHaveBeenCalledWith("2026-10-01:2026-10-31");
  });
});
