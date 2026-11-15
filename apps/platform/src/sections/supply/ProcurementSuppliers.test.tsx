import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProcurementSuppliers } from "./ProcurementSuppliers";
import type { Me } from "../../shell/model";
const client = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../../api/client", () => ({ api: client }));
const vendor = {
  id: "vendor",
  name: "Поставщик для проверки",
  country: "Россия",
  language: "Русский",
  status: "found",
  version: 3,
  lead_days: 14,
  moq: 1,
  pack_size: 1,
  profile: { version: 0, details: {} },
  contracts: [],
  orders: [],
  quotes: [],
  products: [{ id: "sku", code: "SKU-1", name: "Товар", version: 2 }],
};
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
function setup(write: boolean) {
  client.GET.mockImplementation((path: string) =>
    ok(
      path.endsWith("/suppliers")
        ? { items: [vendor], can_write: write }
        : vendor,
    ),
  );
  client.POST.mockImplementation(() => ok({ id: "created" }));
  const query = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const me: Pick<Me, "roles" | "permissions" | "available_roles"> = {
    roles: ["head"],
    permissions: ["suppliers.read", ...(write ? ["suppliers.write"] : [])],
    available_roles: { head: "Руководитель" },
  };
  render(
    <QueryClientProvider client={query}>
      <ProcurementSuppliers me={me} search="" />
    </QueryClientProvider>,
  );
  return userEvent.setup();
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
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
describe("Карточка поставщика", () => {
  it("при правке поставщика сохраняет страну независимо от незаполненного профиля", async () => {
    const user = setup(true);
    await user.click(
      await screen.findByRole("button", { name: /Поставщик для проверки/ }),
    );
    await user.click(await screen.findByRole("button", { name: "Изменить" }));
    expect((screen.getByLabelText("Страна") as HTMLInputElement).value).toBe(
      "Россия",
    );
    expect((screen.getByLabelText("Название") as HTMLInputElement).value).toBe(
      vendor.name,
    );
  });
  it("сохраняет замечание к договору только после заполнения цитаты из текста", async () => {
    const user = setup(true);
    await user.click(
      await screen.findByRole("button", { name: /Поставщик для проверки/ }),
    );
    await user.click(
      await screen.findByRole("button", { name: "Добавить договор" }),
    );
    const form = screen
      .getByRole("heading", { name: "Новый договор" })
      .closest("section")!;
    await user.type(within(form).getByLabelText("Номер договора"), "Договор-1");
    await user.type(
      within(form).getByLabelText("Название договора"),
      "Поставка товара",
    );
    await user.type(
      within(form).getByLabelText("Текст договора"),
      "Оплата в течение 10 дней. Поставка партии товара.",
    );
    for (const name of ["Оплата", "Качество", "Ответственность", "Доставка"])
      await user.type(within(form).getByLabelText(name), "Условия договора");
    await user.click(
      within(form).getByRole("button", { name: "Добавить замечание" }),
    );
    expect(
      (
        within(form).getByRole("button", {
          name: "Сохранить",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    await user.type(
      within(form).getByLabelText("Цитата из договора"),
      "Оплата в течение 10 дней",
    );
    await user.type(
      within(form).getByLabelText("Замечание"),
      "Согласовать срок оплаты",
    );
    await user.click(
      within(form).getByRole("checkbox", { name: "Существенное отклонение" }),
    );
    await user.click(within(form).getByRole("button", { name: "Сохранить" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith(
        "/v3/supply/procurement/contracts",
        expect.objectContaining({
          body: expect.objectContaining({
            supplier_id: "vendor",
            deviations: [
              {
                clause: "payment",
                source_quote: "Оплата в течение 10 дней",
                comment: "Согласовать срок оплаты",
                severe: true,
              },
            ],
          }),
        }),
      ),
    );
  });
  it("сохраняет КП с точной строкой цены, выбранным SKU и поставщиком", async () => {
    const user = setup(true);
    await user.click(
      await screen.findByRole("button", { name: /Поставщик для проверки/ }),
    );
    await user.click(
      await screen.findByRole("button", { name: "Добавить КП" }),
    );
    const form =
      screen
        .getByRole("heading", { name: "Новое коммерческое предложение" })
        .closest("section") ?? screen.getByRole("dialog");
    await user.type(within(form).getByLabelText("Количество, шт."), "25");
    await user.type(
      within(form).getByLabelText("Цена за единицу в валюте предложения"),
      "12.34",
    );
    await user.type(
      within(form).getByLabelText("Документ / источник предложения"),
      "КП для проверки",
    );
    await user.click(
      within(form).getByRole("button", { name: "Сохранить предложение" }),
    );
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith(
        "/v3/supply/procurement/supplier-quotes",
        expect.objectContaining({
          body: expect.objectContaining({
            supplier_id: "vendor",
            sku_id: "sku",
            quantity: 25,
            unit_price: "12.34",
            currency: "RUB",
            exchange_rate: "1",
          }),
        }),
      ),
    );
  });
  it("при чтении карточки не предлагает создание поставщика, КП или договора", async () => {
    const user = setup(false);
    expect(
      screen.queryByRole("button", { name: "Новый поставщик" }),
    ).toBeNull();
    await user.click(
      await screen.findByRole("button", { name: /Поставщик для проверки/ }),
    );
    await screen.findByRole("heading", { name: "Коммерческие предложения" });
    expect(screen.queryByRole("button", { name: "Добавить КП" })).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Добавить договор" }),
    ).toBeNull();
    expect(client.POST).not.toHaveBeenCalled();
  });
});
