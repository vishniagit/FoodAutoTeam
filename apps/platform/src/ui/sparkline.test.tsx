import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Sparkline } from "./primitives";
afterEach(cleanup);
it("uses its own range even for small changes far above zero and marks the last point", () => {
  const { container } = render(<Sparkline values={[1000, 1001, 1002]} />);
  const line = container.querySelector('path[fill="none"]')!;
  expect(line.getAttribute("d")).toContain("0.00 32.00");
  expect(line.getAttribute("d")).toContain("120.00 4.00");
  expect(container.querySelector("circle")?.getAttribute("cy")).toBe("4");
});
it("centres constant series and preserves gaps instead of drawing across missing values", () => {
  const { container } = render(<Sparkline values={[5, null, 5]} />);
  expect(container.querySelectorAll('path[fill="none"]')).toHaveLength(2);
  expect(container.querySelector("circle")?.getAttribute("cy")).toBe("18");
});
it("draws no marker for an entirely missing series", () => {
  const { container } = render(<Sparkline values={[null, null]} />);
  expect(container.querySelector("circle,path")).toBeNull();
});
