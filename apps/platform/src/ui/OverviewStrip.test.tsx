import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { OverviewStrip } from "./OverviewStrip";

afterEach(cleanup);

it("distinguishes zero from missing data and names the scope", () => {
  render(<OverviewStrip label="Сводка" metrics={[
    { label: "Загружено", value: 0, note: "из 12" },
    { label: "Остаток", value: null },
  ]} />);
  expect(screen.getByLabelText("Сводка").textContent).toContain("Загружено0из 12");
  expect(screen.getByText("—").tagName).toBe("DD");
});

it("does not reserve space without permitted metrics", () => {
  const { container } = render(<OverviewStrip label="Сводка" metrics={[]} />);
  expect(container.childElementCount).toBe(0);
});
