import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../api/client";
import ExpenseCreate from "./ExpenseCreate";
import { selectedRemovedPlans } from "./Imports";
import { inputCopy as t } from "./inputCopy";
import { f } from "./copy";
import { ExportButton, readFile } from "./InputShared";
import type { components } from "../../api/schema";
vi.mock("../../api/client", () => ({ api: { POST: vi.fn() } }));
beforeEach(() =>
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  ),
);
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
const dictionary: components["schemas"]["FinanceDictionary"] = {
  accounts: [{ code: "manual", name: "Ручной учёт", version: 1 }],
  categories: [
    { code: "rent", name: "Аренда", kind: "opex", direction: "out" },
  ],
  payroll_access: false,
};
it("keeps an expense form and its stable id after a conflict", async () => {
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue({
    error: { detail: "stale" },
    response: new Response(null, { status: 409 }),
  } as never);
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { mutations: { retry: false } } })
      }
    >
      <ExpenseCreate month="2026-11" dictionary={dictionary} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: t.add }));
  fireEvent.change(screen.getByLabelText(f.amount), {
    target: { value: "123,45" },
  });
  Element.prototype.scrollIntoView = vi.fn();
  fireEvent.click(screen.getByRole("combobox", { name: f.category }));
  fireEvent.click(await screen.findByRole("option", { name: "Аренда" }));
  fireEvent.click(screen.getByRole("button", { name: f.save }));
  await screen.findByRole("alert");
  expect(screen.getByRole("dialog")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: f.save }));
  await waitFor(() => expect(api.POST).toHaveBeenCalledTimes(2));
  const first = (api.POST as unknown as import("vitest").Mock).mock.calls[0][1] as {
    body: { id: string; amount: string };
  };
  const second = (api.POST as unknown as import("vitest").Mock).mock.calls[1][1] as {
    body: { id: string };
  };
  expect(first.body.amount).toBe("123.45");
  expect(first.body.id).toBe(second.body.id);
});
it("rejects an empty upload before reading it", async () => {
  await expect(readFile(new File([], "empty.xlsx"))).rejects.toThrow(
    t.invalidFile,
  );
});

it("подтверждает группой только выбранные пропавшие планы", () => {
  const missing = { reason: "missing_from_source", can_apply: true };
  expect(selectedRemovedPlans([
    { ...missing, id: "month", target_type: "plan" },
    { ...missing, id: "dated", before: { planned: true } },
    { ...missing, id: "fact", before: { planned: false } },
    { ...missing, id: "unselected", target_type: "plan" },
    { ...missing, id: "blocked", can_apply: false, target_type: "plan" },
  ], ["month", "dated", "fact", "blocked"])).toEqual(["month", "dated"]);
});

it.each([undefined, "in" as const, "" as const])("exports the journal with its direction through the shared workbook button: %s", async (direction) => {
  vi.stubGlobal("URL", { createObjectURL: () => "blob:export", revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue({ data: new Blob(["xlsx"]), response: new Response(null, {
    headers: { "Content-Disposition": "attachment; filename=\"journal.xlsx\"" },
  }) } as never);
  render(<ExportButton body={{ kind: "expenses", months: "2026-10", ...(direction === undefined ? {} : { direction }) }} />);
  fireEvent.click(screen.getByRole("button", {name: t.export}));
  await waitFor(() => expect(api.POST).toHaveBeenCalledOnce());
  expect((api.POST as unknown as import("vitest").Mock).mock.calls[0][1]).toMatchObject({body: {direction: direction ?? "out", months: "2026-10"}});
  expect(screen.queryByRole("alert")).toBeNull();
});
