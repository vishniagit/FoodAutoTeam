import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import AIConfirmation from "./AIConfirmation";
afterEach(cleanup);
it("shows rows, batches and budget before enqueue and requires a deliberate confirmation", () => {
  const confirm = vi.fn();
  render(
    <AIConfirmation
      estimate={{
        rows: 21,
        batches: 2,
        estimated_cost: "0.02",
        budget_remaining: "12.34",
        ready: true,
      }}
      title="Заполнить пустые"
      busy={false}
      close={() => {}}
      confirm={confirm}
    />,
  );
  expect(confirm).not.toHaveBeenCalled();
  expect(screen.getByText("21")).toBeTruthy();
  expect(screen.getByText("2")).toBeTruthy();
  expect(screen.getByText(/12,34 ₽/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Заполнить пустые" }));
  expect(confirm).toHaveBeenCalledOnce();
});
it("keeps an exhausted budget visible and blocks the run", () => {
  render(
    <AIConfirmation
      estimate={{
        rows: 21,
        batches: 2,
        estimated_cost: "0.02",
        budget_remaining: "0",
        ready: false,
        reason: "ИИ-бюджет исчерпан",
      }}
      title="Заполнить пустые"
      busy={false}
      close={() => {}}
      confirm={() => {}}
    />,
  );
  expect(
    (
      screen.getByRole("button", {
        name: "Заполнить пустые",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  expect(screen.getByRole("alert").textContent).toBe("ИИ-бюджет исчерпан");
});
