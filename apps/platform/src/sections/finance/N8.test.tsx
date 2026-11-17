import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import NewArticles from "./NewArticles";
import PnlArticles from "./PnlArticles";
import { n8 as t } from "./n8-copy";
import { pnlRows, monthlyArticles } from "./n8-model";
import type { PnlMonth } from "./model";
import { f } from "./copy";
vi.mock("../../api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), PATCH: vi.fn() },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn() } }));
const answer = (data: unknown) => ({ data, response: new Response() }) as never;
const dictionary: components["schemas"]["FinanceDictionary"] = {
  accounts: [],
  payroll_access: true,
  categories: [
    { code: "rent", name: "Аренда", direction: "out", kind: "opex" },
  ],
};
const catalog = {
  items: [
    {
      id: "rent-id",
      name: "Аренда склада",
      parent_code: "company_opex",
      active: true,
      version: 3,
    },
  ],
  parents: [
    {
      code: "company_opex",
      label: "Расходы компании",
      group: "company",
      sign: -1,
    },
  ],
};
const unknown = ["Аренда Подольск", "Аренда офиса"].map((label) => ({
  label,
  direction: "out",
  count: 3,
  amount: "1500.00",
  version: 0,
  source_id: null,
  suggestion: {
    category_code: "rent",
    kind: "opex",
    name: "Аренда",
    confidence: 0.9,
  },
}));
function month(overrides: Partial<PnlMonth> = {}): PnlMonth {
  return {
    refreshing: false,
    hidden_unresolved_count: 0,
    month: "2026-10",
    version: 7,
    source_hash: "a".repeat(64),
    status: "draft",
    rows: [
      {
        code: "company_opex",
        label: "Расходы компании",
        group: "company",
        sign: -1,
        amount: "2000",
        draft_amount: "2000",
        status: "complete",
        complete: true,
        issues: [],
        manual: {},
        auto: { basis_hash: "b".repeat(64) },
        source_proof: "b".repeat(64),
        contributing: true,
        manual_stale: false,
      },
    ],
    totals: [],
    waterfall: [],
    waterfall_groups: [],
    can_write: true,
    can_close: false,
    can_transition: true,
    payroll_access: true,
    settings: {},
    budget: {},
    forecast: {},
    readiness: {},
    blockers: [],
    history: [],
    ...overrides,
  };
}
function mount(node: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
  return render(node, {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}
async function choose(label: string, option: string) {
  fireEvent.click(await screen.findByRole("combobox", { name: label }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
}
beforeEach(() => {
  history.replaceState({}, "", "/finance?tab=expenses&new_articles=1");
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = vi.fn();
  (api.GET as unknown as import("vitest").Mock).mockImplementation(async (path: string) =>
    answer(
      path === "/v3/finance/rules/unknown"
        ? { items: unknown }
        : path === "/v3/pnl/articles"
          ? catalog
          : path === "/v3/pnl"
            ? { months: [month({ version: 8 })] }
            : { items: [] },
    ),
  );
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue(
    answer({
      preview_hash: "c".repeat(64),
      operations: 2,
      monthly_plans: 1,
      protected_count: 4,
      amounts: { combined: "1500.00" },
    }),
  );
  (api.PUT as unknown as import("vitest").Mock).mockResolvedValue(answer(month()));
  (api.PATCH as unknown as import("vitest").Mock).mockResolvedValue(answer(catalog.items[0]));
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
it.each(["out", "in"] as const)(
  "accepts a suggestion after preview with its CAS hash, including expense refunds (%s)",
  async (direction) => {
    (api.GET as unknown as import("vitest").Mock).mockImplementation(async (path: string) =>
      answer({
        items:
          path === "/v3/finance/rules/unknown"
            ? unknown.map((item) => ({ ...item, direction }))
            : [],
      }),
    );
    mount(<NewArticles dictionary={dictionary} writable />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: t.accept }))[0],
    );
    expect(screen.queryByRole("button", { name: t.saveRule })).toBeNull();
    expect(
      screen.getByRole("combobox", { name: t.chooseLabel }).textContent,
    ).toContain("Аренда");
    fireEvent.click(screen.getByRole("button", { name: t.preview }));
    await screen.findByText(t.protected(4));
    expect(api.PUT).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: t.saveRule }));
    await waitFor(() =>
      expect(api.PUT).toHaveBeenCalledWith("/v3/finance/rules", {
        body: expect.objectContaining({
          label: unknown[0].label,
          direction,
          category_code: "rent",
          kind: "opex",
          version: 0,
          preview_hash: "c".repeat(64),
          source_id: null,
        }),
      }),
    );
  },
);
it("previews every selected suggestion before saving the batch", async () => {
  mount(<NewArticles dictionary={dictionary} writable />);
  for (const item of unknown)
    fireEvent.click(
      await screen.findByRole("checkbox", { name: t.select(item.label) }),
    );
  fireEvent.click(screen.getByRole("button", { name: /Принять подсказки/ }));
  fireEvent.click(screen.getByRole("button", { name: t.preview }));
  fireEvent.click(await screen.findByRole("button", { name: t.saveRules }));
  await waitFor(() => expect(api.PUT).toHaveBeenCalledTimes(2));
  expect(api.POST).toHaveBeenCalledTimes(2);
  expect((api.POST as unknown as import("vitest").Mock).mock.invocationCallOrder.at(-1)).toBeLessThan(
    (api.PUT as unknown as import("vitest").Mock).mock.invocationCallOrder[0],
  );
});
it("hides mapping actions without finance.write and explains an empty result", async () => {
  (api.GET as unknown as import("vitest").Mock).mockResolvedValue(answer({ items: [] }));
  mount(<NewArticles dictionary={dictionary} writable={false} />);
  await screen.findByText(t.matched);
  expect(screen.queryByRole("button", { name: t.accept })).toBeNull();
  expect(screen.queryByRole("button", { name: t.choose })).toBeNull();
});
it("creates, renames and hides a catalog article using its version", async () => {
  mount(<PnlArticles month={month()} writable />);
  fireEvent.click(screen.getByRole("button", { name: t.catalog }));
  await screen.findByText("Аренда склада");
  fireEvent.change(screen.getByLabelText(t.name), {
    target: { value: "Новая статья" },
  });
  await choose(t.parent, "Расходы компании");
  fireEvent.submit(screen.getByRole("form", { name: t.create }));
  await waitFor(() =>
    expect(api.POST).toHaveBeenCalledWith("/v3/pnl/articles", {
      body: { name: "Новая статья", parent_code: "company_opex" },
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: t.rename }));
  fireEvent.change(screen.getAllByLabelText(t.name)[0], {
    target: { value: "Склад" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  await waitFor(() =>
    expect(api.PATCH).toHaveBeenCalledWith(
      "/v3/pnl/articles/{identity}",
      expect.objectContaining({
        body: { version: 3, name: "Склад", active: true },
      }),
    ),
  );
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "Сохранить" })).toBeNull(),
  );
  fireEvent.click(screen.getByRole("button", { name: t.hide }));
  await waitFor(() =>
    expect(api.PATCH).toHaveBeenLastCalledWith(
      "/v3/pnl/articles/{identity}",
      expect.objectContaining({
        body: { version: 3, name: "Склад", active: false },
      }),
    ),
  );
});
async function addMonth() {
  mount(<PnlArticles month={month()} writable />);
  fireEvent.click(screen.getByRole("button", { name: t.add }));
  await choose(t.article, "Аренда склада · Расходы компании");
  fireEvent.click(
    within(screen.getByRole("form", { name: t.monthArticles })).getByRole(
      "button",
      { name: t.add },
    ),
  );
  fireEvent.change(screen.getByLabelText(f.amount, { exact: true }), {
    target: { value: "1 234,50" },
  });
  fireEvent.change(screen.getByLabelText(t.basis), {
    target: { value: "Договор аренды" },
  });
  fireEvent.click(screen.getByRole("checkbox", { name: t.verified }));
}
it("saves the whole monthly list with decimal money and the source proof", async () => {
  await addMonth();
  fireEvent.submit(screen.getByRole("form", { name: t.monthArticles }));
  await waitFor(() =>
    expect(api.PUT).toHaveBeenCalledWith("/v3/pnl/{month}/articles", {
      params: { path: { month: "2026-10" } },
      body: {
        version: 7,
        source_hash: "a".repeat(64),
        items: [
          {
            article_id: "rent-id",
            catalog_version: 3,
            amount: "1234.50",
            effect: "detail",
            source_note: "Договор аренды",
            verified: true,
            source_proof: "b".repeat(64),
          },
        ],
      },
    }),
  );
});
it("keeps edits after 409 and requires explicit reload before resubmitting", async () => {
  (api.PUT as unknown as import("vitest").Mock).mockResolvedValue({
    error: { detail: "Версия устарела" },
    response: new Response(null, { status: 409 }),
  } as never);
  await addMonth();
  fireEvent.submit(screen.getByRole("form", { name: t.monthArticles }));
  await screen.findByText(t.conflict);
  expect(screen.getByLabelText(t.basis)).toHaveProperty(
    "value",
    "Договор аренды",
  );
  expect(screen.getByRole("button", { name: t.saveMonth })).toHaveProperty(
    "disabled",
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: t.reload }));
  await waitFor(() => expect(screen.queryByText(t.conflict)).toBeNull());
  expect(api.GET).toHaveBeenCalledWith("/v3/pnl", {
    params: { query: { months: "2026-10", fresh: true } },
  });
});
it.each([true, false])(
  "keeps a closed month read-only, writable=%s",
  async (writable) => {
    mount(
      <PnlArticles month={month({ status: "closed" })} writable={writable} />,
    );
    expect(screen.getByText(t.closed)).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.add })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.catalog }));
    const panel = await screen.findByRole("dialog");
    await within(panel).findByText("Аренда склада");
    expect(
      within(panel).queryByRole("button", { name: t.create }) !== null,
    ).toBe(writable);
  },
);
it("has no catalog or month write controls without finance.write", async () => {
  mount(<PnlArticles month={month()} writable={false} />);
  expect(screen.queryByRole("button", { name: t.add })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: t.catalog }));
  await screen.findByText("Аренда склада");
  expect(screen.queryByRole("button", { name: t.create })).toBeNull();
  expect(screen.queryByRole("button", { name: t.hide })).toBeNull();
});
it("removes the open editor if the month closes during background refresh", async () => {
  const view = mount(<PnlArticles month={month()} writable />);
  fireEvent.click(screen.getByRole("button", { name: t.add }));
  await screen.findByRole("combobox", { name: t.article });
  view.rerender(<PnlArticles month={month({ status: "closed" })} writable />);
  const panel = screen.getByRole("dialog");
  expect(within(panel).getByText(t.closed)).toBeTruthy();
  expect(within(panel).queryByRole("button", { name: t.saveMonth })).toBeNull();
  expect(api.PUT).not.toHaveBeenCalled();
});
it("includes children from earlier compared months and preserves hidden catalog versions", () => {
  const earlier = month();
  earlier.rows.push({
    ...earlier.rows[0],
    code: "custom:old",
    label: "Старая статья",
    parent_code: "company_opex",
    custom: {
      effect: "detail",
      catalog_version: 2,
      source_note: "Старое основание",
      verified: false,
    },
  });
  expect(
    pnlRows([earlier, month({ month: "2026-11" })]).map((row) => row.code),
  ).toEqual(["company_opex", "custom:old"]);
  expect(monthlyArticles(earlier)[0]).toMatchObject({
    article_id: "old",
    catalog_version: 2,
    effect: "detail",
  });
});
