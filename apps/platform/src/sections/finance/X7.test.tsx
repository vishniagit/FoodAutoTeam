import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { QuickExpenseForm } from "./QuickExpense";
import {
  confident,
  defaultAccount,
  repeatExpense,
  type Suggested,
} from "./x7-model";
import ExpenseReview from "./ExpenseReview";
import { f } from "./copy";
import { inputCopy } from "./inputCopy";
import { x7 as t } from "./x7-copy";
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), POST: vi.fn() } }));
vi.mock("sonner", () => ({ toast: { success: vi.fn() } }));
const dictionary: components["schemas"]["FinanceDictionary"] = {
  accounts: [
    { code: "manual", name: "Ручной", version: 1 },
    { code: "bank", name: "Банк", version: 1 },
  ],
  categories: [
    { code: "rent", name: "Аренда", kind: "opex", direction: "out" },
  ],
  payroll_access: false,
};
const row: components["schemas"]["Expense"] = {
  id: "previous",
  version: 1,
  paid_on: "2026-10-05",
  period: "2026-10-01",
  amount: "123.45",
  account: "bank",
  direction: "out",
  kind: "opex",
  category_code: "rent",
  category: "Аренда",
  counterparty: "Арендодатель",
  note: "Офис",
  planned: false,
  review: false,
  source: {},
  links: {},
  vat: null,
};
const answer = (data: unknown) =>
  ({ data, response: new Response(null, { status: 200 }) }) as never;
function mount(node: React.ReactNode) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: { retry: false, gcTime: 0 },
            mutations: { retry: false },
          },
        })
      }
    >
      {node}
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = vi.fn();
  (api.POST as unknown as import("vitest").Mock).mockImplementation(async (path, options) =>
    path === "/v3/expenses"
      ? answer({ ...row, ...(options as { body: object }).body })
      : answer(null),
  );
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
it("uses only an available last account and repeats with a new date", () => {
  expect(defaultAccount("bank", dictionary.accounts!)).toBe("bank");
  expect(defaultAccount("missing", dictionary.accounts!)).toBe("manual");
  expect(repeatExpense(row, "2026-11-16")).toEqual({
    day: "2026-11-16",
    amount: "123.45",
    category: "rent",
    account: "bank",
    counterparty: "Арендодатель",
    note: "Офис",
  });
});
it("Ctrl+N focuses the amount, Tab advances, Enter saves three expenses and retains the user's account", async () => {
  const user = userEvent.setup();
  mount(
    <QuickExpenseForm
      dictionary={dictionary}
      defaults={{ account: "bank", last: row }}
      keyboard
    />,
  );
  expect(
    screen.getByRole("combobox", { name: inputCopy.account }).textContent,
  ).toContain("Банк");
  for (let i = 0; i < 3; i++) {
    fireEvent.keyDown(window, { ctrlKey: true, key: "n" });
    expect(document.activeElement).toBe(screen.getByLabelText(f.amount));
    await user.type(screen.getByLabelText(f.amount), "25,30");
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("combobox", { name: f.category }),
    );
    fireEvent.click(screen.getByRole("combobox", { name: f.category }));
    fireEvent.click(await screen.findByRole("option", { name: "Аренда" }));
    await user.click(screen.getByLabelText(f.comment));
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(screen.getByLabelText(f.amount)).toHaveProperty("value", ""),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: t.repeat })).not.toHaveProperty(
        "disabled",
        true,
      ),
    );
  }
  const calls = (
    (api.POST as unknown as import("vitest").Mock).mock.calls as unknown as [
      string,
      { body: { id: string; account: string; amount: string } },
    ][]
  ).filter(([path]) => path === "/v3/expenses");
  expect(calls).toHaveLength(3);
  const bodies = calls.map(
    ([, options]) =>
      (options as { body: { id: string; account: string; amount: string } })
        .body,
  );
  expect(new Set(bodies.map((b) => b.id)).size).toBe(3);
  expect(
    bodies.every((b) => b.amount === "25.30" && b.account === "bank"),
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: t.repeat }));
  expect(screen.getByLabelText(f.amount)).toHaveProperty("value", "25.30");
});
it("reserves AI suggestions and accepts only confidence >= 0.9", () => {
  const items = [0.89, 0.9, 1].map((confidence, i) => ({
    expense: { ...row, id: String(i) },
    suggestion: {
      category_code: "rent",
      confidence,
      source: "ai" as const,
      explanation: "ИИ",
    },
  }));
  expect(confident(items).map((r) => r.expense.id)).toEqual(["1", "2"]);
});
it.each(["chip", "picker"])(
  "keeps one expense after an upload failure and removes the rejected receipt using %s",
  async (control) => {
    (api.GET as unknown as import("vitest").Mock).mockResolvedValue(answer({ object_version: 1 }));
    (api.POST as unknown as import("vitest").Mock).mockImplementation(async (path, options) => {
      if (path === "/v3/expenses")
        return answer({ ...row, ...(options as { body: object }).body });
      if (path === "/v3/files/{object_type}/{object_id}")
        return {
          error: { detail: "Некорректный PDF" },
          response: new Response(null, { status: 422 }),
        } as never;
      return answer(null);
    });
    const user = userEvent.setup();
    mount(
      <QuickExpenseForm
        dictionary={dictionary}
        defaults={{ account: "bank", last: row }}
        keyboard
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: t.repeat }));
    await user.upload(
      screen.getByLabelText(t.receipt),
      new File(["broken"], "bad.pdf", { type: "application/pdf" }),
    );
    fireEvent.click(screen.getByRole("button", { name: t.saveNext }));
    await screen.findByRole("alert");
    fireEvent.click(
      screen.getByRole("button", {
        name: control === "chip" ? `${t.removeReceipt}: bad.pdf` : "Убрать",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: t.saveNext }));
    await waitFor(() =>
      expect(screen.getByLabelText(f.amount)).toHaveProperty("value", ""),
    );
    const calls = (api.POST as unknown as import("vitest").Mock).mock.calls as unknown as [
      string,
      unknown,
    ][];
    expect(calls.filter(([path]) => path === "/v3/expenses")).toHaveLength(1);
  },
);
it("shows server count and amount before accepting confident suggestions", async () => {
  const items: Suggested[] = [0.9, 1, 0.7].map((confidence, i) => ({
    expense: { ...row, id: String(i) },
    suggestion: {
      category_code: "rent",
      confidence,
      source: "history",
      explanation: "По истории",
    },
  }));
  (api.GET as unknown as import("vitest").Mock).mockImplementation(async (path) =>
    path === "/v3/expenses/suggestions"
      ? answer({ items, has_more: false, count: 3 })
      : answer({ items: [] }),
  );
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue(
    answer({ count: 2, amount: "246.90", preview_hash: "a".repeat(64) }),
  );
  mount(
    <ExpenseReview
      month="2026-11"
      me={{ permissions: ["finance.read", "finance.write"] } as never}
      dictionary={dictionary}
    />,
  );
  fireEvent.click(
    await screen.findByRole("button", { name: `${t.acceptAll} · 2` }),
  );
  await screen.findByRole("dialog");
  expect(screen.getByRole("dialog").textContent).toContain("246");
  expect((api.POST as unknown as import("vitest").Mock).mock.calls[0]).toMatchObject([
    "/v3/expenses/suggestions/preview",
    {
      body: {
        items: [
          { id: "0", version: 1 },
          { id: "1", version: 1 },
        ],
      },
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: t.confirm }));
  await waitFor(() => expect(api.POST).toHaveBeenCalledTimes(2));
  expect((api.POST as unknown as import("vitest").Mock).mock.calls[1][0]).toBe(
    "/v3/expenses/suggestions/accept",
  );
});
