import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import UnitArticles from "./UnitArticles";
import { unitSync as t } from "../finance/unit-sync-copy";
import { ff } from "./fulfillment-copy";
const api = vi.hoisted(() => ({ GET: vi.fn(), PATCH: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
function mount(write = true) {
  api.GET.mockResolvedValue(
    ok({
      items: [
        {
          id: "link",
          name: "Альфа",
          version: 4,
          sku_id: "sku",
          factor: "2",
          status: "pending",
          evidence: { reason: "Проверьте код" },
        },
      ],
      products: [{ id: "sku", code: "111", name: "Продукт" }],
    }),
  );
  api.PATCH.mockResolvedValue(ok({}));
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <UnitArticles
        me={
          {
            permissions: ["finance.read", ...(write ? ["finance.write"] : [])],
          } as Me
        }
      />
    </QueryClientProvider>,
  );
}
it("сохраняет выбор товара с коэффициентом и версией только по явному действию", async () => {
  mount();
  const user = userEvent.setup();
  const factor = await screen.findByRole("spinbutton", {
    name: `${t.factor}: Альфа`,
  });
  await user.clear(factor);
  await user.type(factor, "3");
  expect(api.PATCH).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: t.confirm }));
  expect(api.PATCH).toHaveBeenCalledWith("/v3/finance/unit-links/{identity}", {
    params: { path: { identity: "link" } },
    body: { action: "confirm", version: 4, sku_id: "sku", factor: "3" },
  });
});
it("чтение не показывает кнопки подтверждения и отклонения", async () => {
  mount(false);
  await screen.findByText("Проверьте код");
  expect(screen.queryByRole("button", { name: t.confirm })).toBeNull();
  expect(screen.queryByRole("button", { name: t.reject })).toBeNull();
  expect(screen.getByRole("button", { name: t.decisionHistory })).toBeTruthy();
});
it("поиск скрывает неподходящие артикулы без изменения решений", async () => {
  mount();
  await screen.findByText("Проверьте код");
  await userEvent.type(
    screen.getByRole("textbox", { name: ff.search }),
    "нет такого артикула",
  );
  expect(screen.queryByRole("heading", { name: "Альфа" })).toBeNull();
  expect(screen.getByText(ff.empty)).toBeTruthy();
  expect(api.PATCH).not.toHaveBeenCalled();
});
