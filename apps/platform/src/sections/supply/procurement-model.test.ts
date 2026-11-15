import { describe, expect, it, vi } from "vitest";
import {
  binding,
  orderSeed,
  quantityProblem,
  receiptProblem,
  printHtml,
} from "./procurement-model";
describe("Заказ поставщику и приёмка", () => {
  it("открывает браузерную печать и освобождает документ после завершения", () => {
    const originalURL = globalThis.URL;
    const revoke = vi.fn();
    vi.stubGlobal(
      "URL",
      class extends originalURL {
        static createObjectURL = () => "blob:order-print";
        static revokeObjectURL = revoke;
      },
    );
    try {
      printHtml("<!doctype html><title>Заказ</title>", "Заказ.html");
      const frame = document.querySelector("iframe")!;
      const target = frame.contentWindow!;
      const print = vi
        .spyOn(target, "print")
        .mockImplementation(() => undefined);
      vi.spyOn(target, "focus").mockImplementation(() => undefined);
      frame.dispatchEvent(new Event("load"));
      expect(print).toHaveBeenCalledOnce();
      target.dispatchEvent(new Event("afterprint"));
      expect(frame.isConnected).toBe(false);
      expect(revoke).toHaveBeenCalledWith("blob:order-print");
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("не назначает произвольного поставщика без подтверждённой связи с SKU", () => {
    expect(
      orderSeed({ suppliers: [{ id: "unrelated" }] }, { id: "sku" })
        .supplier_id,
    ).toBe("");
  });
  it("берёт выбранный SKU, основного поставщика и его цену, сохраняя отсутствие количества", () => {
    const seed = orderSeed(
      {
        primary: [{ sku_id: "a", supplier_id: "vendor" }],
        suppliers: [{ id: "other" }],
        prices: [
          { sku_id: "a", supplier_id: "other", unit_cost: "50" },
          { sku_id: "a", supplier_id: "vendor", unit_cost: "75.25" },
        ],
      },
      { id: "a", quantity: null },
    );
    expect(seed).toMatchObject({
      sku_id: "a",
      supplier_id: "vendor",
      unit_cost: "75.25",
      quantity: "",
    });
  });
  it("проверяет целое количество, минимум и упаковку без выдумывания отсутствующих параметров", () => {
    expect(quantityProblem("", {})).toBeTruthy();
    expect(quantityProblem("2.5", {})).toBeTruthy();
    expect(quantityProblem("9", { moq: 10, pack_size: 5 })).toBeTruthy();
    expect(quantityProblem("11", { moq: 10, pack_size: 5 })).toBeTruthy();
    expect(quantityProblem("15", { moq: 10, pack_size: 5 })).toBe("");
    expect(quantityProblem("3", { moq: null, pack_size: null })).toBe("");
  });
  it("разрешает излишек при закрытии, проверяет брак и явное закрытие последней партии", () => {
    const draft = { received: "8", defective: "2", close_order: "true" };
    expect(receiptProblem(draft, { outstanding: 10 })).toBe("");
    expect(
      receiptProblem({ ...draft, received: "11" }, { outstanding: 10 }),
    ).toBe("");
    expect(receiptProblem({ ...draft, received: "11", close_order: "false" }, { outstanding: 10 })).toBeTruthy();
    expect(
      receiptProblem({ ...draft, defective: "9" }, { outstanding: 10 }),
    ).toBeTruthy();
    expect(
      receiptProblem({ ...draft, received: "2.5" }, { outstanding: 10 }),
    ).toBeTruthy();
    expect(
      receiptProblem(
        { ...draft, received: "10", close_order: "false" },
        { outstanding: 10 },
      ),
    ).toBeTruthy();
    expect(
      receiptProblem({ ...draft, close_order: "false" }, { outstanding: 10 }),
    ).toBe("");
  });
  it("читает условия пары без потери CAS версии", () => {
    expect(binding({ binding: { id: "b", version: 4, moq: 5 } })).toEqual({
      id: "b",
      version: 4,
      moq: 5,
    });
    expect(binding({ binding: null })).toEqual({});
  });
});
