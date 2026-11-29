// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ShopSettings } from "./ShopSettings";
import { ShopWizard } from "./ShopWizard";
import {
  feedAddress,
  filterShop,
  shopCurl,
  type ShopProduct,
} from "./shop-model";
import type { SiteOptions } from "./site-model";

const verbs = vi.hoisted(() => ({ GET: vi.fn(), PUT: vi.fn(), POST: vi.fn() }));
vi.mock("../../api/client", () => ({ api: verbs }));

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
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

const options: SiteOptions = {
  categories: [],
  characteristics: [],
  origins: [],
  profile: { brand: "", links: {}, facts: [], version: 0 },
  rates: { browser: 600, server: 120, feed: 30 },
  scopes: {
    nomenclature: "Номенклатура",
    fulfillment: "Остатки фулфилмента (склад 1С)",
    prices: "Цены",
  },
};

const item: ShopProduct = {
  id: "sku-shop",
  code: "TO-152",
  name: "Арахис",
  barcode: "0123456789012",
  price: 250,
  photo_url: null,
  status: "active",
  status_label: "Активен",
  excluded: false,
  updated_at: null,
  reserve_units: null,
  max_units: null,
  version: 0,
  fulfillment: {
    uid: "sku-shop",
    code: "TO-152",
    barcode: "0123456789012",
    quantity: 71,
    on_hand: 120,
    stale: false,
    as_of: "2026-11-29",
    received_at: "2026-11-29T08:00:00Z",
    deductions: [
      { reason: "reserve", label: "Резерв для площадок", quantity: 12 },
    ],
  },
};

describe("Интернет-магазин", () => {
  it("ищет по штрихкоду и совмещает фильтры", () => {
    const rows = [
      item,
      {
        ...item,
        id: "other",
        name: "Хлопья",
        code: "TO-153",
        barcode: null,
        excluded: true,
      },
    ];
    expect(
      filterShop(rows, "0123456789012", new Set(["stock", "photo"])),
    ).toEqual([item]);
    expect(
      filterShop(rows, "  хлопЬЯ ", new Set(["barcode", "excluded"])),
    ).toEqual([rows[1]]);
    expect(filterShop(rows, "TO-152", new Set(["excluded"]))).toEqual([]);
  });

  it("показывает расчёт и запрещает менеджеру менять выгрузку", async () => {
    verbs.GET.mockResolvedValue({
      response: new Response(),
      data: {
        snapshot: null,
        price_source: "sku",
        price_source_label: "Цена из каталога товаров",
        exported_count: 1,
        items: [item],
      },
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ShopSettings options={options} writable={false} />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("heading", { name: "Товары для магазина" }),
    ).toBeTruthy();
    const table = screen.getByRole("table", { name: "Товары для магазина" });
    expect(within(table).getByText("71")).toBeTruthy();
    expect(within(table).getByText(/Резерв для площадок/)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Подключить магазин" }),
    ).toBeNull();
    expect(
      screen.queryByRole("checkbox", { name: "Не выгружать TO-152" }),
    ).toBeNull();
  });

  it("создаёт ключ фида с выбранными разделами и проверяет выдачу", async () => {
    const key = "stf_" + "A".repeat(40);
    verbs.POST.mockResolvedValueOnce({
      response: new Response(),
      data: {
        key,
        client: {
          scopes: ["nomenclature", "fulfillment"],
          allowed_ips: ["192.0.2.0/24"],
        },
      },
    });
    verbs.POST.mockResolvedValueOnce({
      response: new Response(),
      data: { count: 1, scopes: ["nomenclature", "fulfillment"], rows: [item] },
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ShopWizard options={options} close={vi.fn()} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Продолжить" }));
    fireEvent.change(screen.getByLabelText("Разрешённые IP-адреса"), {
      target: { value: "192.0.2.0/24" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Цены" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Создать ключ" }));
    });
    expect(verbs.POST).toHaveBeenCalledWith("/v3/settings/site/clients", {
      body: {
        name: "Интернет-магазин",
        kind: "feed",
        scopes: ["nomenclature", "fulfillment"],
        allowed_ips: ["192.0.2.0/24"],
        rate_per_minute: 30,
      },
    });
    expect(
      ((await screen.findByLabelText("Каталог YML")) as HTMLInputElement).value,
    ).toBe(feedAddress(location.origin, "catalog.yml", key));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Проверить" }));
    });
    expect(verbs.POST).toHaveBeenLastCalledWith(
      "/v3/settings/site/clients/check",
      { body: { key, format: "catalog.yml" } },
    );
    expect(
      await screen.findByText("Строк в результате: 1. Показаны первые 20."),
    ).toBeTruthy();
    const example = shopCurl("https://shop.example", "sts_123");
    expect(example).toContain("X-Api-Key: sts_123");
    expect(example).not.toContain("key=");
  });
});
