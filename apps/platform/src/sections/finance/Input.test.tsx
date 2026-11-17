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
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import ExpenseCreate from "./ExpenseCreate";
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
  vi.mocked(mockApi.POST).mockResolvedValue({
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
  const first = vi.mocked(mockApi.POST).mock.calls[0][1] as {
    body: { id: string; amount: string };
  };
  const second = vi.mocked(mockApi.POST).mock.calls[1][1] as {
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

it.each([undefined, "in" as const, "" as const])("exports the journal with its direction through the shared workbook button: %s", async (direction) => {
  vi.stubGlobal("URL", { createObjectURL: () => "blob:export", revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  vi.mocked(mockApi.POST).mockResolvedValue({ data: new Blob(["xlsx"]), response: new Response(null, {
    headers: { "Content-Disposition": "attachment; filename=\"journal.xlsx\"" },
  }) } as never);
  render(<ExportButton body={{ kind: "expenses", months: "2026-10", ...(direction === undefined ? {} : { direction }) }} />);
  fireEvent.click(screen.getByRole("button", {name: t.export}));
  await waitFor(() => expect(api.POST).toHaveBeenCalledOnce());
  expect(vi.mocked(mockApi.POST).mock.calls[0][1]).toMatchObject({body: {direction: direction ?? "out", months: "2026-10"}});
  expect(screen.queryByRole("alert")).toBeNull();
});
