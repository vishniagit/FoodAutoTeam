import { describe, expect, it } from "vitest";
import type { ColumnDef } from "@tanstack/react-table";
import { columnKind, isNumericColumn } from "./table-meta";

const col = (meta?: ColumnDef<unknown>["meta"]) =>
  ({ meta }) as ColumnDef<unknown, unknown>;

describe("H18 column kinds", () => {
  it("reads the kind from the header, the id and a sample value", () => {
    expect(columnKind(col(), "a", "Обычно за неделю, шт.")).toBe("number");
    expect(columnKind(col(), "a", "За вычетом возвратов, ₽")).toBe("money");
    expect(columnKind(col(), "a", "Доля возвратов, %")).toBe("percent");
    expect(columnKind(col(), "a", "Срок задачи")).toBe("date");
    expect(columnKind(col(), "a", "SKU / артикул")).toBe("code");
    expect(columnKind(col(), "a", "Комментарий и основание")).toBe("longtext");
    expect(columnKind(col(), "a", "Решение")).toBe("longtext");
    expect(columnKind(col(), "a", "Причина")).toBe("longtext");
    expect(columnKind(col(), "a", "Название")).toBe("longtext");
    expect(columnKind(col(), "note", "")).toBe("longtext");
    expect(columnKind(col(), "a", "Статус")).toBe("text");
    expect(columnKind(col(), "count", "Открыто", 12)).toBe("number");
    expect(columnKind(col(), "actions", "Действия")).toBe("actions");
  });
  it("keeps an explicit kind and an explicit non-numeric flag", () => {
    expect(columnKind(col({ kind: "longtext" }), "a", "Цена, ₽")).toBe(
      "longtext",
    );
    expect(columnKind(col({ numeric: false }), "a", "Остаток", 3)).toBe("text");
    expect(isNumericColumn(col({ kind: "money" }), "a")).toBe(true);
    expect(isNumericColumn(col({ kind: "code" }), "a", 551715098)).toBe(false);
  });
  it("does not mistake words that merely contain a unit for a count", () => {
    expect(columnKind(col(), "a", "Штрафы площадки")).toBe("text");
    expect(columnKind(col(), "a", "Товар")).toBe("longtext");
  });
});
