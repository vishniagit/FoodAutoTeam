import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Tabs } from "./ContentTabs";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const items = [
  { value: "pnl", label: "P&L" },
  { value: "expenses", label: "Расходы и журнал" },
  { value: "last", label: "Последняя вкладка", content: "Содержимое" },
];
function viewport(phone: boolean) {
  vi.stubGlobal("matchMedia", () => ({
    matches: phone,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(160);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(360);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    function (this: HTMLElement) {
      const index = items.findIndex((item) => this.textContent === item.label);
      const left =
        index < 0 ? 0 : index * 120 - (this.parentElement?.scrollLeft ?? 0);
      return {
        left,
        right: left + (index < 0 ? 160 : 120),
        width: index < 0 ? 160 : 120,
      } as DOMRect;
    },
  );
}
it("reveals a deep-linked tab by moving only its own scrollport and updates both edge cues", () => {
  viewport(true);
  render(
    <Tabs value="last" onChange={vi.fn()} items={items} label="Финансы" />,
  );
  const list = screen.getByRole("tablist");
  expect(list.scrollLeft).toBe(200);
  expect(list.dataset.scrollStart).toBe("true");
  expect(list.dataset.scrollEnd).toBe("false");
  list.scrollLeft = 80;
  fireEvent.scroll(list);
  expect(list.dataset.scrollStart).toBe("true");
  expect(list.dataset.scrollEnd).toBe("true");
  list.scrollLeft = 0;
  fireEvent.scroll(list);
  expect(list.dataset.scrollStart).toBe("false");
  expect(screen.getByRole("tabpanel").textContent).toBe("Содержимое");
});
it("reveals a newly active tab and preserves Radix keyboard navigation", async () => {
  viewport(true);
  const change = vi.fn();
  const { rerender } = render(
    <Tabs value="pnl" onChange={change} items={items} />,
  );
  const user = userEvent.setup();
  screen.getByRole("tab", { name: "P&L" }).focus();
  await user.keyboard("{End}");
  expect(change).toHaveBeenCalledWith("last");
  rerender(<Tabs value="last" onChange={change} items={items} />);
  expect(screen.getByRole("tablist").scrollLeft).toBe(200);
  rerender(<Tabs value="pnl" onChange={change} items={items} />);
  expect(screen.getByRole("tablist").scrollLeft).toBe(0);
});
it("leaves desktop geometry to the existing tab styles", () => {
  viewport(false);
  render(<Tabs value="last" onChange={vi.fn()} items={items} />);
  const list = screen.getByRole("tablist");
  expect(list.scrollLeft).toBe(0);
  expect(list.dataset.scrollEnd).toBeUndefined();
});
