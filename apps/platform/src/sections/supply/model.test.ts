import { describe, expect, it } from "vitest";
import {
  availableTabs,
  excludedAccountLabels,
  lotStatus,
  orderQuantity,
  remainingInLots,
  filterRows,
  regionRows,
  stale,
  toggleSelection,
  urgent,
} from "./model";
import { numeric } from "../../ui/Operations";
describe("Закупки: доступы, срочность и неизвестные значения", () => {
  it("не превращает пустые значения в ноль", () => {
    for (const v of [null, undefined, "", " ", true, [], {}, "NaN"])
      expect(numeric(v)).toBeNull();
    expect(numeric("0")).toBe(0);
  });
  it("убирает префиксы площадок из названий исключённых кабинетов", () => {
    expect(excludedAccountLabels([
      { provider: "ozon", label: "OZON / OZON · основной кабинет" },
      { provider: "ozon", label: "OZON" },
      { provider: "ym", label: "Яндекс Маркет: Запасной" },
    ])).toEqual(["Яндекс Маркет · Запасной", "Ozon", "Ozon · основной кабинет"]);
  });
  it("сортирует по сроку заказа, затем по запасу", () => {
    const data = [
      { id: "c", name: "В", days_stock: "2" },
      { id: "b", name: "Б", pipeline: { order_by: "2026-11-16" } },
      { id: "a", name: "А", pipeline: { order_by: "2026-11-14" } },
    ];
    expect(urgent(data, "urgency").map((r) => r.id)).toEqual(["a", "b", "c"]);
    expect(data[0].id).toBe("c");
  });
  it("показывает менеджеру доступные складские чтения", () => {
    expect(availableTabs({ permissions: ["catalog.read"] })).toEqual([
      "stock",
      "warehouse",
      "marketplace",
      "stuck",
      "turnover",
    ]);
    expect(availableTabs({ permissions: ["procurement.read"] })).toEqual([
      "replenishment",
      "fulfillment",
      "orders",
      "lots",
    ]);
  });
  it("ищет по всем словам и сохраняет нулевые остатки", () => {
    expect(
      filterRows(
        [{ code: "SKU-1", name: "Ореховый батончик", stock: 0 }],
        "sku-1 орех",
      ),
    ).toHaveLength(1);
  });
  it("помечает старые снимки, не придумывает время отсутствующих", () => {
    expect(stale("2026-11-01", 24, Date.parse("2026-11-15"))).toBe(true);
    expect(stale(null)).toBe(false);
  });
  it("раскрывает регионы с уникальными ключами и точными количествами", () => {
    const result = regionRows([
      {
        id: "s",
        external_sku: "e",
        name: "Товар",
        clusters: [
          { cluster: "Москва", ship: 0 },
          { cluster: "Урал", ship: null },
        ],
      },
    ]);
    expect(result.map((r) => r.ship)).toEqual([0, null]);
    expect(new Set(result.map((r) => r.id)).size).toBe(2);
  });
  it("ограничивает выбор 50 позициями и не дублирует строки", () => {
    expect(toggleSelection(["a"], ["a", "b"], true)).toEqual(["a", "b"]);
    expect(toggleSelection(["a", "b"], ["a"], false)).toEqual(["b"]);
    expect(
      toggleSelection(
        [],
        Array.from({ length: 70 }, (_, i) => String(i)),
        true,
      ),
    ).toHaveLength(50);
  });
});

it("различает пустое, ноль и введённое положительное количество", () => {
  for (const value of [undefined, "", "0", "-1", "1.5", "10000001"])
    expect(orderQuantity({ quantity: null }, value)).toBeNull();
  expect(orderQuantity({ quantity: 0 }, "10008")).toBe(10008);
  expect(orderQuantity({ quantity: 24 })).toBe(24);
  expect(orderQuantity({ quantity: 24 }, "")).toBeNull();
});

it("суммирует остатки партий независимо от статуса и применяет единые подписи", () => {
  expect(remainingInLots([])).toBeNull();
  expect(remainingInLots([{ remaining: 53, state: "soon" }, { remaining: 104, state: "quarantine" }])).toBe(157);
  expect(lotStatus({ state: "soon", days_left: 24 })).toContain("24");
  expect(lotStatus({ state: "ok", days_left: 24 })).toBe(lotStatus({ state: "soon", days_left: 24 }));
});
