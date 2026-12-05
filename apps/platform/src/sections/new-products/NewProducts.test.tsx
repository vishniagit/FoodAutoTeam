import { u22 } from "../../i18n/u22";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../api/client";
import Forms from "./forms";
import { t } from "./copy";
import { factoryPath, safeLink } from "./model";
import { result } from "./request";
vi.mock("../../api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn() },
}));
// Radix Checkbox (IR23 «Сразу исследовать рынок») measures itself; jsdom has no ResizeObserver.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver;
beforeEach(() => {
  (api.GET as unknown as import("vitest").Mock).mockImplementation(async (path: string) => ({
    data: path.endsWith("/availability") ? { available: true } : { data: { products: [], suppliers: [] } },
    response: new Response(),
  }));
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue({
    data: { data: { id: "created" } },
    response: new Response(),
  } as never);
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
function form() {
  const close = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Forms mode="idea" close={close} />
    </QueryClientProvider>,
  );
  return close;
}
it("creates an idea from entered prices and fees, leaving unknown market factors empty", async () => {
  const close = form();
  const research = screen.getByRole("checkbox", { name: /Сразу исследовать рынок/ });
  await waitFor(() => expect(research.getAttribute("data-state")).toBe("checked"));
  fireEvent.change(screen.getByLabelText(t.name), {
    target: { value: "Ягодная гранола" },
  });
  fireEvent.change(screen.getByLabelText(u22.ideas.concept), {
    target: { value: "Новое предложение" },
  });
  for (const [label, value] of [
    [t.price, "200.01"],
    [t.cost, "50.02"],
    [t.fees, "25"],
    [t.margin, "20"],
  ])
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: t.save }));
  await waitFor(() => expect(api.POST).toHaveBeenCalled());
  expect((api.POST as unknown as import("vitest").Mock).mock.calls[0]).toEqual([
    "/v3/new-products/ideas",
    {
      body: expect.objectContaining({
        price: "200.01",
        cost: "50.02",
        fees_pct: "25",
        min_margin_pct: "20",
        components: {},
      }),
    },
  ]);
  await waitFor(() => expect(close).toHaveBeenCalled());
  // IR23: «Сразу исследовать рынок» is on by default — the research starts for the new idea.
  expect((api.POST as unknown as import("vitest").Mock).mock.calls[1]).toEqual([
    "/v3/new-products/ideas/{identity}/market-research",
    { params: { path: { identity: "created" } }, body: { request_key: expect.any(String) } },
  ]);
});
it("keeps the form open and explains a core validation failure", async () => {
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue({
    error: { detail: "Версия идеи изменилась" },
    response: new Response(null, { status: 409 }),
  } as never);
  const close = form();
  fireEvent.submit(
    screen.getByRole("button", { name: t.save }).closest("form")!,
  );
  await screen.findByRole("alert");
  expect(screen.getByRole("alert").textContent).toContain(
    "Версия идеи изменилась",
  );
  expect(close).not.toHaveBeenCalled();
});
it("encodes the selected SKU and rejects executable or credential-bearing source links", () => {
  expect(factoryPath("one&sku=two")).toBe("/factory?sku=one%26sku%3Dtwo");
  expect(safeLink("javascript:alert(1)")).toBeUndefined();
  expect(safeLink("https://user:secret@example.test/path")).toBeUndefined();
  expect(safeLink("https://example.test/path")).toBe(
    "https://example.test/path",
  );
});
it("shows validation messages without echoing input values", async () => {
  await expect(
    result(
      Promise.resolve({
        response: new Response(null, { status: 422 }),
        error: {
          detail: [{ msg: "Укажите основание", input: "private-value" }],
        },
      }),
    ),
  ).rejects.toThrow("Укажите основание");
});

it("preserves authored channel economics when editing a dossier without sending computed fields", async () => {
  (api.PUT as unknown as import("vitest").Mock).mockResolvedValue({
    data: { data: {} },
    response: new Response(),
  } as never);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Forms
        mode="edit"
        close={() => {}}
        detail={{
          item: {
            id: "dossier",
            kind: "dossier",
            title: "Разработка",
            stage: "economics",
            version: 3,
            sku_id: "sku",
            updated_at: "2026-11-15T00:00:00Z",
          },
          data: {
            title: "Разработка",
            owner: "Автор",
            specification: "Требования к продукту",
            supplier_id: "supplier",
            economics: [
              {
                channel: "WB",
                price: "200.01",
                cost: "50.02",
                fees_pct: "25",
                logistics: "5",
                ad_pct: "2",
                returns_unit: "1",
                tax_unit: "1",
                min_margin_pct: "20",
                source_note: "КП поставщика",
                margin_ok: true,
                profit: "90.01",
              },
            ],
          },
          source: "Ручные данные",
          history: [],
          actions: [],
          samples: [],
          suppliers: [],
          rfqs: [],
          quotes: [],
          launches: [],
          checks: [],
        }}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: t.save }));
  await waitFor(() => expect(api.PUT).toHaveBeenCalled());
  const call = (api.PUT as unknown as import("vitest").Mock).mock.calls[0];
  expect(call).toEqual([
    "/v3/new-products/dossiers/{identity}",
    expect.objectContaining({
      body: expect.objectContaining({
        version: 3,
        economics: [
          expect.objectContaining({
            price: "200.01",
            source_note: "КП поставщика",
          }),
        ],
      }),
    }),
  ]);
  expect(JSON.stringify(call)).not.toContain("margin_ok");
  expect(JSON.stringify(call)).not.toContain("profit");
});
