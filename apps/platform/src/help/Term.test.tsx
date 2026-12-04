import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Term } from "./Term";
import { DataWarning, DryRunBanner } from "../ui/DataWarning";

afterEach(() => vi.unstubAllGlobals());

it("describes a term on keyboard focus, dismisses with Escape, and opens on activation", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  const user = userEvent.setup();
  render(<Term id="drr" />);
  const term = screen.getByRole("button", { name: "ДРР" });
  await user.tab();
  const tip = await screen.findByRole("tooltip");
  expect(tip.id).toBe(term.getAttribute("aria-describedby"));
  expect(tip.textContent).toContain("Доля рекламных расходов");
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("tooltip")).toBeNull();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("tooltip")).toBeTruthy();
});

it("shows the data issue, impact and next action together", () => {
  render(<DataWarning title="Нет остатков" impact="Пополнение не рассчитано" action={<a href="/settings?tab=onec">Проверить приём</a>} />);
  expect(screen.getByRole("status").textContent).toContain("Пополнение не рассчитано");
  expect(screen.getByRole("link", { name: "Проверить приём" }).getAttribute("href")).toBe("/settings?tab=onec");
});

it("shows the trial banner only when the server has disabled live writes", () => {
  const view = render(<DryRunBanner liveWrites={undefined} />);
  expect(screen.queryByRole("status")).toBeNull();
  view.rerender(<DryRunBanner liveWrites={false} />);
  expect(screen.getByRole("status").textContent).toBe("Пробный режим: на площадку ничего не отправляется");
  view.rerender(<DryRunBanner liveWrites />);
  expect(screen.queryByRole("status")).toBeNull();
});
