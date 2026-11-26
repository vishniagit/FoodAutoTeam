import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import Fulfillment, { composition } from "./Fulfillment";
import { ff as t } from "./fulfillment-copy";
import { unitSync } from "../finance/unit-sync-copy";

const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
const product = { id: "can", code: "CAN", name: "Банка", is_component: true };
const article = {
  id: "article",
  kind: "article",
  code: "CAN",
  name: "Банка",
  status: "pending",
  confidence: "medium",
  version: 2,
  proposal: { sku_id: "can", factor: "1" },
  quantity: "11646",
  explanation: "Проверьте вкус",
};
const kit = {
  id: "kit",
  kind: "kit",
  code: "KIT",
  name: "Набор 4 банки",
  status: "confirmed_claude",
  confidence: "high",
  version: 1,
  proposal: {
    sku_id: "kit-product",
    factor: "1",
    components: [{ sku_id: "can", quantity: 4 }],
  },
  can_assemble: 2911,
  ready: 7,
  available: 2918,
};
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
function mount(
  permissions = ["procurement.read", "procurement.write", "catalog.write"],
  payroll = false,
) {
  api.GET.mockImplementation((path: string) => {
    if (path === "/v3/finance/dictionary") return ok({ payroll_access: payroll });
    if (path === "/v3/finance/unit-links") return ok({ items: [], products: [] });
    return ok(
      path.endsWith("/history")
        ? {
            items: [
              {
                id: "h",
                actor: "Claude",
                at: "2026-11-15",
                before: null,
                after: { status: "confirmed_claude", proposal: kit.proposal },
              },
            ],
          }
        : { items: [article, kit], products: [product], pending: 1 },
    );
  });
  api.POST.mockImplementation(() => ok({ updated: 1 }));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Fulfillment me={{ permissions, roles: ["head"] } as Me} />
    </QueryClientProvider>,
  );
}

it("показывает артикулы юнит-экономики только с личным финансовым доступом", async () => {
  const permissions = ["procurement.read", "finance.read"];
  mount(permissions);
  await screen.findByText("Проверьте вкус", { exact: false });
  expect(screen.queryByRole("tab", { name: unitSync.articles })).toBeNull();
  expect(api.GET).not.toHaveBeenCalledWith("/v3/finance/unit-links");

  cleanup();
  mount(permissions, true);
  await userEvent.click(await screen.findByRole("tab", { name: unitSync.articles }));
  expect(api.GET).toHaveBeenCalledWith("/v3/finance/unit-links");
});

it("выбор сам по себе не подтверждает; отправляется версия выбранной строки", async () => {
  mount();
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("checkbox", { name: `${t.select}: CAN` }),
  );
  expect(api.POST).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: `${t.selected} (1)` }));
  expect(api.POST).toHaveBeenCalledWith("/v3/supply/fulfillment/review", {
    body: { items: [{ id: "article", version: 2, action: "confirm" }] },
  });
});

it("переключение вкладки очищает выбор и редактирование сохраняет состав", async () => {
  // jsdom lacks pointer capture; the status select (Radix) needs it to open.
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.hasPointerCapture = () => false;
  window.HTMLElement.prototype.releasePointerCapture = vi.fn();
  mount();
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("checkbox", { name: `${t.select}: CAN` }),
  );
  await user.click(screen.getByRole("tab", { name: t.kits }));
  expect(
    (
      screen.getByRole("button", {
        name: `${t.selected} (0)`,
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  // Confirmed kits are hidden until the person asks for all statuses.
  expect(screen.getByText(t.allDone)).toBeTruthy();
  expect(screen.queryByRole("button", { name: t.edit })).toBeNull();
  await user.click(screen.getByRole("combobox", { name: t.status }));
  await user.click(screen.getByRole("option", { name: t.allStatuses }));
  await user.click(screen.getByRole("button", { name: t.edit }));
  const dialog = screen.getByRole("dialog");
  const count = within(dialog).getByRole("spinbutton", {
    name: `${t.count} 1`,
  });
  await user.clear(count);
  await user.type(count, "6");
  await user.click(within(dialog).getByRole("button", { name: t.save }));
  expect(api.POST).toHaveBeenCalledWith("/v3/supply/fulfillment/review", {
    body: {
      items: [
        {
          id: "kit",
          version: 1,
          action: "confirm",
          proposal: {
            sku_id: "kit-product",
            factor: "1",
            new_is_component: true,
            components: [{ sku_id: "can", quantity: 6 }],
          },
        },
      ],
    },
  });
});

it("просмотр не показывает запись, история описывает было и стало", async () => {
  mount(["procurement.read"]);
  const user = userEvent.setup();
  await screen.findByText("Проверьте вкус", { exact: false });
  expect(screen.queryByRole("button", { name: t.confirm })).toBeNull();
  await user.click(screen.getByRole("button", { name: t.history }));
  expect(
    // R25: the system actor «Claude» reads as «ИИ» on screen.
    await within(screen.getByRole("dialog")).findByText("ИИ"),
  ).toBeTruthy();
  expect(within(screen.getByRole("dialog")).getByText(t.initial)).toBeTruthy();
});

it("состав указывает код, название и количество, пустой вариант подписан", () => {
  expect(composition(kit.proposal, [product])).toBe("CAN · Банка × 4");
  expect(composition({}, [])).toBe(t.noParts);
  expect(composition({ sku_id: "kit", components: [] }, [], "kit")).toBe(t.noParts);
});
