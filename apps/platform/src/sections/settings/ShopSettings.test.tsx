// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ShopSettings } from "./ShopSettings";
import { ShopWizard } from "./ShopWizard";
import { SiteAccess } from "./SiteAccess";
import {
  feedAddress,
  fillHandover,
  initialProfile,
  profilePreset,
  profileScopes,
  type ProfileOptions,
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

const profileOptions: ProfileOptions = {
  groups: [
    {
      id: "ids",
      label: "Идентификаторы",
      scopes: ["nomenclature", "fulfillment"],
      fields: ["uid", "code", "barcode"],
    },
    {
      id: "basic",
      label: "Название и статус",
      scopes: ["nomenclature"],
      fields: ["name", "status"],
    },
    {
      id: "stock",
      label: "Остаток для продажи",
      scopes: ["fulfillment"],
      fields: ["quantity"],
    },
    { id: "prices", label: "Цены", scopes: ["prices"], fields: ["price"] },
  ],
  presets: [
    {
      id: "sku_stock",
      label: "SKU и остатки",
      groups: ["ids", "basic", "stock"],
    },
  ],
  statuses: { active: "Активен", paused: "На паузе", archived: "В архиве" },
  categories: ["Орехи"],
};
const chosen = initialProfile(profileOptions);
const reply = (data: object) => ({ data, response: new Response() });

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

  it("показывает профиль и первые строки, создаёт ключ фида с ограничениями", async () => {
    const key = "stf_" + "A".repeat(40);
    verbs.GET.mockResolvedValue(reply(profileOptions));
    verbs.POST.mockImplementation((path: string) =>
      Promise.resolve(
        reply(
          path.endsWith("/profile-preview")
            ? {
                csv: "Код;Остаток\nTO-152;71",
                fields: ["code", "quantity"],
                count: 1,
              }
            : path.endsWith("/check")
              ? {
                  count: 1,
                  scopes: ["nomenclature", "fulfillment"],
                  rows: [item],
                }
              : {
                  key,
                  client: {
                    id: "shop",
                    scopes: ["nomenclature", "fulfillment"],
                    allowed_ips: ["192.0.2.0/24"],
                  },
                },
        ),
      ),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ShopWizard options={options} close={vi.fn()} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Продолжить" }));
    expect(await screen.findByText("Код;Остаток TO-152;71")).toBeTruthy();
    expect(
      screen.getByRole("combobox", { name: "Состав данных" }).textContent,
    ).toContain("SKU и остатки");
    expect(verbs.POST).toHaveBeenCalledWith(
      "/v3/settings/site/clients/profile-preview",
      expect.objectContaining({
        body: {
          profile: chosen,
          scopes: ["nomenclature", "fulfillment"],
          format: "catalog.csv",
        },
      }),
    );
    fireEvent.click(
      screen.getByRole("checkbox", { name: "Включить компоненты" }),
    );
    fireEvent.change(screen.getByLabelText("Максимум остатка, шт."), {
      target: { value: "10" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Продолжить" }));
    fireEvent.change(screen.getByLabelText("Разрешённые IP-адреса"), {
      target: { value: "192.0.2.0/24" },
    });
    fireEvent.change(screen.getByLabelText("Запросов в минуту"), {
      target: { value: "28" },
    });
    fireEvent.change(screen.getByLabelText("Дата отзыва по сроку (UTC)"), {
      target: { value: "2026-12-31" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Создать ключ" }));
    expect(
      (await screen.findByLabelText<HTMLInputElement>("Каталог YML")).value,
    ).toBe(feedAddress(location.origin, "catalog.yml", key));
    expect(verbs.POST).toHaveBeenCalledWith("/v3/settings/site/clients", {
      body: {
        name: "Интернет-магазин",
        kind: "feed",
        purpose: "shop",
        profile: { ...chosen, include_components: true, max_units: 10 },
        scopes: ["nomenclature", "fulfillment"],
        allowed_ips: ["192.0.2.0/24"],
        rate_per_minute: 28,
        expires_at: "2026-12-31T00:00:00Z",
      },
    });
    expect(
      screen.getByRole("button", {
        name: "Скачать инструкцию для магазина (HTML)",
      }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Проверить" }));
    expect(await screen.findByText("Строк в результате · 1.")).toBeTruthy();
    expect(verbs.POST).toHaveBeenLastCalledWith(
      "/v3/settings/site/clients/check",
      {
        body: { key, format: "catalog.yml" },
      },
    );
    const example = shopCurl("https://shop.example", "sts_123");
    expect(example).toContain("X-Api-Key: sts_123");
    expect(example).not.toContain("key=");
  });

  it("определяет пресеты и разделы и подставляет ключ только в реквизиты", () => {
    expect(profilePreset(profileOptions, chosen)).toBe("sku_stock");
    expect(
      profileScopes(profileOptions, { ...chosen, groups: ["ids", "stock"] }),
    ).toEqual(["fulfillment"]);
    expect(
      profileScopes(profileOptions, {
        ...chosen,
        groups: ["ids", "basic", "prices"],
      }),
    ).toEqual(["nomenclature", "prices"]);
    const key = "sts_" + "B".repeat(40);
    const text =
      "Название ВАШ_КЛЮЧ; <code data-shop-credential>X-Api-Key: ВАШ_КЛЮЧ</code>";
    expect(fillHandover(text)).toBe(text);
    expect(fillHandover(text, key)).toBe(
      `Название ВАШ_КЛЮЧ; <code data-shop-credential>X-Api-Key: ${key}</code>`,
    );
    const markdown = "<!-- shop-credential -->\n\n```\n?key=ВАШ_КЛЮЧ\n```";
    expect(fillHandover(markdown, key)).toBe(markdown.replace("ВАШ_КЛЮЧ", key));
  });

  it.each([true, false])(
    "действия ключа магазина с правом записи %s",
    async (writable) => {
      verbs.GET.mockImplementation((path: string) =>
        Promise.resolve(
          reply(
            path.endsWith("/clients")
              ? [
                  {
                    id: "shop",
                    name: "Магазин 1",
                    kind: "feed",
                    purpose: "shop",
                    profile: chosen,
                    profile_label: "SKU и остатки",
                    scopes: ["nomenclature", "fulfillment"],
                    allowed_ips: [],
                    version: 2,
                    rate_per_minute: 30,
                    created_at: "2026-11-29T00:00:00Z",
                  },
                ]
              : profileOptions,
          ),
        ),
      );
      render(
        <QueryClientProvider client={new QueryClient()}>
          <SiteAccess options={options} writable={writable} />
        </QueryClientProvider>,
      );
      const trigger = await screen.findByRole("button", {
        name: "Действия · Магазин 1",
      });
      fireEvent.keyDown(trigger, { key: "ArrowDown" });
      const menu = await screen.findByRole("menu");
      const profile = within(menu).queryByRole("menuitem", {
        name: "Состав данных",
      });
      expect(!!profile).toBe(writable);
      const handover = within(menu).getByRole("menuitem", {
        name: "Инструкция для магазина",
      });
      if (profile) {
        verbs.POST.mockResolvedValue(reply({ csv: "", fields: [], count: 0 }));
        verbs.PUT.mockResolvedValue(reply({ version: 3 }));
        fireEvent.click(profile);
        const dialog = await screen.findByRole("dialog", {
          name: "Состав данных",
        });
        fireEvent.click(
          await within(dialog).findByRole("checkbox", { name: "Цены" }),
        );
        fireEvent.click(
          within(dialog).getByRole("button", {
            name: "Сохранить состав данных",
          }),
        );
        await waitFor(() => {
          expect(verbs.PUT).toHaveBeenCalledWith(
            "/v3/settings/site/clients/{identity}",
            expect.objectContaining({
              body: expect.objectContaining({
                version: 2,
                scopes: ["nomenclature", "fulfillment", "prices"],
              }),
            }),
          );
        });
      } else {
        fireEvent.click(handover);
        expect(
          await screen.findByRole("dialog", {
            name: "Инструкция для магазина",
          }),
        ).toBeTruthy();
        expect(
          screen.getByText(
            "Ключ выдан при создании. Если он потерян, создайте новый ключ.",
          ),
        ).toBeTruthy();
      }
    },
  );
});
