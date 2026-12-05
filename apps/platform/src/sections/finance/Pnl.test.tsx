import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../api/client";
import { f } from "./copy";
import { FinanceFreshness } from "./FinanceFreshness";
import Pnl from "./Pnl";
import type { PnlMonth } from "./model";
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), PUT: vi.fn() } }));
const chart = vi.hoisted(() => vi.fn());
vi.mock("../../ui/Chart", () => ({
  default: (props: unknown) => {
    chart(props);
    return null;
  },
}));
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
function month(known = true): PnlMonth {
  return {
    month: "2026-10",
    hidden_unresolved_count: 0,
    version: 7,
    source_hash: "a".repeat(64),
    status: "draft",
    rows: [
      {
        code: "interest",
        label: "Проценты",
        group: "financing",
        sign: -1,
        amount: known ? "100.01" : null,
        draft_amount: known ? "100.01" : null,
        status: "partial",
        complete: false,
        issues: [],
        manual: {
          mode: "auto",
          amount: null,
          source_note: "",
          verified: false,
        },
        auto: { basis_hash: "b".repeat(64) },
        contributing: true,
        manual_stale: false,
      },
    ],
    totals: [
      {
        key: "before_tax",
        label: "Прибыль до налогов",
        amount: null,
        draft_amount: known ? "-100.01" : "0.00",
        complete: false,
        formula: "− Проценты",
        row_codes: ["interest"],
        known_count: known ? 1 : 0,
      },
    ],
    waterfall: [],
    waterfall_groups: [],
    payroll_access: false,
    can_close: false,
    can_write: true,
    can_transition: true,
    settings: {},
    budget: {},
    forecast: {},
    readiness: {},
    blockers: [],
    history: [],
    refreshing: false,
  };
}
function show(data: PnlMonth) {
  (api.GET as unknown as import("vitest").Mock).mockResolvedValue({
    data: {
      months: [data],
      deviations: [],
      row_deviations: [],
      refreshing: false,
    },
    response: new Response(),
  } as never);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Pnl months={["2026-10"]} fresh={false} close={() => {}} />
    </QueryClientProvider>,
  );
}
it("names the affected source, dates its last upload and links to the recovery action", async () => {
  (api.GET as unknown as import("vitest").Mock).mockResolvedValue({
    data: {
      stale_sources: [
        { source: "finance", provider: "wb", last_success_at: "2026-10-25T22:30:00Z" },
        { source: "finance", provider: "ozon", last_success_at: null },
      ],
    },
    response: new Response(),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FinanceFreshness kinds={["finance"]} scope="unit" providers={["wb"]} />
    </QueryClientProvider>,
  );
  const warning = await screen.findByRole("status");
  expect(warning.textContent).toContain("Финансовые отчёты · WB. Последнее обновление 26.10.2026.");
  expect(warning.textContent).toContain("Себестоимость, прибыль или маржа могут быть неполными.");
  expect(warning.textContent).not.toContain("Ozon");
  expect(screen.getByRole("link", { name: "Проверить синхронизацию" }).getAttribute("href"))
    .toBe("/settings?tab=synchronizations");
});

describe("P&L cells", () => {
  it("does not render the zero draft of an entirely unknown total as real money", async () => {
    const { container } = show(month(false));
    await screen.findByRole("heading", { name: f.report });
    const total = container.querySelector('[data-total="2026-10:before_tax"]')!;
    expect(total.textContent).toContain(f.unknown);
    expect(total.textContent).not.toContain("0,00");
    expect(total.textContent).toContain(f.preliminary);
    expect(total.textContent).not.toContain("суммы есть по");
    fireEvent.click(total.querySelector("button.field-help-term")!);
    expect((await screen.findByRole("tooltip")).textContent).toContain("суммы есть по 0 из 1 статей");
  });
  it("requires a comment and sends a decimal string with the version and source proof", async () => {
    const current = month();
    show(current);
    await screen.findByRole("heading", { name: f.report });
    fireEvent.click(
      screen.getByRole("button", { name: /^Изменить: .*Проценты/ }),
    );
    const save = screen.getByRole("button", {
      name: f.save,
    }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(f.amount, { exact: true }), {
      target: { value: "1 234,01" },
    });
    fireEvent.change(screen.getByLabelText(f.comment, { exact: true }), {
      target: { value: "Документ № 6" },
    });
    expect(save.disabled).toBe(false);
    (api.PUT as unknown as import("vitest").Mock).mockResolvedValue({
      data: { ...current, version: 8 },
      response: new Response(),
    } as never);
    fireEvent.click(save);
    await waitFor(() =>
      expect(api.PUT).toHaveBeenCalledWith(
        "/v3/pnl/{month}/manual/{code}",
        expect.objectContaining({
          params: { path: { month: "2026-10", code: "interest" } },
          body: expect.objectContaining({
            amount: "1234.01",
            source_note: "Документ № 6",
            version: 7,
            source_hash: "a".repeat(64),
            source_proof: "b".repeat(64),
            verified: false,
          }),
        }),
      ),
    );
  });
  it("keeps read-only and closed months free of editing controls", async () => {
    show({ ...month(), can_write: false, status: "closed" });
    await screen.findByRole("heading", { name: f.report });
    expect(screen.queryByRole("button", { name: /^Изменить:/ })).toBeNull();
  });
});

it("marks a waterfall of known but unconfirmed P&L contributions as partial", async () => {
  const data = month();
  data.waterfall_groups = [
    { code: "company", label: "Компания", amount: "-100.01", complete: false },
    { code: "result", label: "Результат", amount: "-100.01", complete: false },
  ];
  show(data);
  await waitFor(() => expect(chart).toHaveBeenCalled());
  expect(chart).toHaveBeenLastCalledWith(
    expect.objectContaining({ id: "finance.pnl", partial: true }),
  );
});
