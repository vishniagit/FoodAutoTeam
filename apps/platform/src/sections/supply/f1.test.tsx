import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import type { Me } from "../../shell/model";
import OnecMatching from "./OnecMatching";
import PlanBreakdown from "./PlanBreakdown";
import { dailyDemand } from "./model";
import { f1, moscowToday } from "./f1-copy";

const api = vi.hoisted(() => ({ GET: vi.fn(), PUT: vi.fn(), POST: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("ограничивает дату снимка текущим днём в Москве", () => {
  expect(moscowToday(new Date("2026-11-15T21:05:00Z"))).toBe("2026-11-16");
});

it("предложения не сохраняются до проверки и явного подтверждения человеком", async () => {
  const product = { id: "sku", code: "CAT", name: "Тест F1", components: [] };
  api.GET.mockImplementation((path: string) =>
    ok(
      path.endsWith("matching")
        ? {
            matching_hash: "a".repeat(64),
            items: [
              {
                code: "1C",
                name_1c: "Тест F1",
                total: "120",
                suggestions: [product],
              },
            ],
            products: [product],
          }
        : { items: [] },
    ),
  );
  api.PUT.mockImplementation(() => ok({}));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <OnecMatching
        me={
          {
            roles: ["buyer"],
            permissions: ["procurement.read", "procurement.write"],
          } as Me
        }
        warehouse={{ warehouses: [], settings_version: 0 }}
      />
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: f1.propose }, { timeout: 10000 }),
  );
  expect(api.PUT).not.toHaveBeenCalled();
  expect(
    (screen.getByRole("button", { name: f1.save }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await user.clear(
    screen.getByRole("spinbutton", { name: `${f1.factor}: 1C` }),
  );
  await user.type(
    screen.getByRole("spinbutton", { name: `${f1.factor}: 1C` }),
    "0.5",
  );
  await user.click(screen.getByRole("checkbox", { name: f1.confirmation }));
  await user.click(screen.getByRole("button", { name: f1.save }));
  expect(api.PUT).toHaveBeenCalledWith("/v3/supply/warehouse/matching", {
    body: {
      matching_hash: "a".repeat(64),
      items: [{ code: "1C", sku_id: "sku", factor: "0.5" }],
    },
  });
});

it("показывает все блокировки и входящие в раскрываемой разбивке", async () => {
  render(
    <PlanBreakdown
      value={{
        own: { physical: 100, reserved_shipments: 60 },
        incoming: 20,
        overdue: 10,
        blockers: ["Старый источник", "Есть просроченный заказ 10 шт."],
        rounding: { moq: 12, pack_size: 6, rounded_quantity: 24 },
        channels: [],
      }}
    />,
  );
  await userEvent.click(screen.getByText(f1.details));
  expect(screen.getByText("Старый источник")).toBeTruthy();
  expect(screen.getByText("Есть просроченный заказ 10 шт.")).toBeTruthy();
  expect(screen.getByText(f1.incoming)).toBeTruthy();
});

it("показывает спрос с учётом дней наличия вместо деления на 30", () => {
  expect(
    dailyDemand({ units_30: 30, pipeline: { channels: [{ daily: "2" }] } }),
  ).toBe(2);
  expect(dailyDemand({ units_30: 0 })).toBeNull();
});
