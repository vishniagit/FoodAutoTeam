import {expect, it} from "vitest";
import {tableRowKeys} from "./table-row-keys";

it("keeps unique business IDs and unkeyed list indices", () => {
  expect(tableRowKeys([{id: "product-a"}, {id: 0}, {name: "Unkeyed"}])).toEqual(["product-a", "0", "2"]);
});

it("keeps every SKU/marketplace row without duplicate React keys", () => {
  const rows = [{id: "sku", provider: "wb"}, {id: "sku", provider: "ozon"}, {id: "other"}];
  const keys = tableRowKeys(rows);
  expect(new Set(keys).size).toBe(rows.length);
  expect(keys[2]).toBe("other");
  expect(tableRowKeys(rows)).toEqual(keys);
  expect(rows.map(row => row.id)).toEqual(["sku", "sku", "other"]);
});

it("does not collide with real IDs that look like generated keys or indices", () => {
  const rows = [{id: "1"}, {}, {id: "sku"}, {id: "sku"}, {id: '["row","sku",2]'}];
  const keys = tableRowKeys(rows);
  expect(new Set(keys).size).toBe(rows.length);
  expect(keys[0]).toBe("1");
  expect(keys[4]).toBe('["row","sku",2]');
});
