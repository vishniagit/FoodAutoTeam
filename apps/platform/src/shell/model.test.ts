import { expect, it } from "vitest";
import { jobsPollInterval } from "./jobs-model";
import {
  actionNotice,
  eventKeys,
  addTab,
  objectPath,
  retryDelay,
  safeReturn,
  factoryReturn,
} from "./model";
it("preserves typed object identity and bounds persisted tabs", () => {
  const tabs = Array.from({ length: 20 }, (_, i) => ({
    id: String(i),
    kind: "product" as const,
    title: String(i),
  }));
  expect(addTab(tabs, { id: "1", kind: "task", title: "Задача" })).toHaveLength(
    20,
  );
  expect(
    addTab(tabs, { id: "1", kind: "product", title: "Обновлено" }).at(-1)
      ?.title,
  ).toBe("Обновлено");
  expect(objectPath({ kind: "table", id: "system:sales" })).toBe(
    "/tables/system%3Asales",
  );
});
it("keeps factory SKU and photo step through login while rejecting external editor returns", () => {
  const back = "/factory?sku=sku%3A1&step=3";
  const editor = `/editor?${new URLSearchParams({ sku: "sku:1", return: back })}`;
  expect(factoryReturn(back)).toBe(back);
  expect(safeReturn(editor)).toBe(editor);
  expect(safeReturn(back)).toBe(back);
  for (const bad of [
    "https://evil.test/factory?sku=x&step=3",
    "//evil.test",
    "/factory?sku=x&step=3&redirect=https://evil.test",
    "/factory?sku=x&step=3#evil",
  ]) {
    expect(factoryReturn(bad)).toBeNull();
    expect(
      safeReturn(`/editor?${new URLSearchParams({ sku: "x", return: bad })}`),
    ).toBe("/home");
  }
});
it("rejects external and malformed session return targets", () => {
  for (const path of [
    "https://evil.test",
    "//evil.test",
    "/login",
    "/products/../../settings",
    "/products?redirect=evil",
    "/products\\evil",
  ])
    expect(safeReturn(path)).toBe("/home");
  expect(safeReturn("/products/sku-1")).toBe("/products/sku-1");
});
it("backs off without exceeding thirty seconds", () => {
  expect([0, 1, 2, 3, 4, 5, 10].map(retryDelay)).toEqual([
    1000, 2000, 4000, 8000, 16000, 30000, 30000,
  ]);
});
it("only action errors and confirmations qualify for system notifications", () => {
  expect(actionNotice("mp_action", { status: "failed" })).toBe("actionFailed");
  expect(actionNotice("mp_action", { status: "verify_failed" })).toBe(
    "actionFailed",
  );
  expect(actionNotice("notification", { kind: "approval.waiting" })).toBe(
    "actionConfirmation",
  );
  expect(actionNotice("ai_job", { status: "failed" })).toBeNull();
  expect(actionNotice("mp_action", { status: "done" })).toBeNull();
});

it("refreshes sales queries when a worker publishes a sales snapshot", () => {
  expect(eventKeys.snapshot_updated).toContain("sales");
});

it("keeps background job polling fast during work and infrequent when idle", () => {
  expect(jobsPollInterval(false, 1)).toBe(4_000);
  expect(jobsPollInterval(true, 0)).toBe(15_000);
  expect(jobsPollInterval(false, 0)).toBe(120_000);
  expect(eventKeys.ai_job).toContain("jobs");
  expect(eventKeys.sync_completed).toContain("jobs");
});

it("preserves saved registry links through sign-in and rejects redirect parameters", () => {
  const id = "01234567-89ab-cdef-0123-456789abcdef";
  for (const route of [
    "/products",
    "/tasks",
    "/supply?tab=stock",
    "/finance?tab=expenses",
  ]) {
    const path = `${route}${route.includes("?") ? "&" : "?"}view=${id}`;
    expect(safeReturn(path)).toBe(path);
    expect(safeReturn(`${path}&redirect=evil`)).toBe("/home");
  }
});
