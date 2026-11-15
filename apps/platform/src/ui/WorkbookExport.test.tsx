import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import {
  ExportButton,
  responseFilename,
  downloadWorkbook,
} from "./WorkbookExport";
import { output as t } from "../i18n/exports";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("uses the server Unicode filename for binary and JSON workbooks", () => {
  const name = "финансы-журнал-2026-11.xlsx";
  const response = new Response(null, {
    headers: {
      "Content-Disposition": `attachment; filename="export.xlsx"; filename*=UTF-8''${encodeURIComponent(name)}`,
    },
  });
  expect(responseFilename(response)).toBe(name);
  const create = vi.fn(() => "blob:file"),
    revoke = vi.fn();
  vi.stubGlobal("URL", { createObjectURL: create, revokeObjectURL: revoke });
  const clicked: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    clicked.push(this.download);
  });
  downloadWorkbook({ blob: new Blob(["binary"]), response });
  downloadWorkbook({ filename: name, content_base64: btoa("binary") });
  expect(clicked).toEqual([name, name]);
  expect(create).toHaveBeenCalledTimes(2);
  expect(() => responseFilename(new Response())).toThrow(t.filenameMissing);
});
it("prevents repeated clicks while running and exposes server failures", async () => {
  let fail!: (error: Error) => void;
  const run = vi.fn(
    () =>
      new Promise<never>((_, reject) => {
        fail = reject;
      }),
  );
  render(<ExportButton run={run} />);
  fireEvent.click(screen.getByRole("button", { name: t.xlsx }));
  expect(
    (screen.getByRole("button", { name: t.busy }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fail(new Error("Сократите период выгрузки"));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toBe(
      "Сократите период выгрузки",
    ),
  );
  expect(run).toHaveBeenCalledTimes(1);
});

it("gives chart image/CSV files an object and period instead of a generic name", async () => {
  const { chartFilename } = await import("./chart-download");
  const { prepareChart, defaults } = await import("./chart-model");
  const data = prepareChart(
    {
      labels: ["01.10.2026", "02.10.2026"],
      unit: "₽",
      series: [{ id: "wb", label: "WB", values: [1367416.32, null] }],
    },
    defaults,
  );
  expect(chartFilename("Выручка / WB", data, "csv")).toMatch(
    /^графики-Выручка-WB-.+\.csv$/,
  );
  expect(chartFilename("Выручка / WB", data, "png")).toMatch(
    /^графики-Выручка-WB-.+\.png$/,
  );
});

it("describes chart conditions with display names instead of internal IDs", async () => {
  const { exportConditions } = await import("./chart-download");
  const { defaults } = await import("./chart-model");
  const { charts: t } = await import("../i18n/charts");
  const conditions = exportConditions(
    { ...defaults, hidden: ["wb", "ozon"], breakdown: "original" },
    "Продажи",
    "Выручка",
  );
  expect(conditions[t.breakdown]).toBe(t.original);
  expect(conditions[t.platforms]).toBe("Скрыты: WB, Ozon");
  const custom = exportConditions(
    { ...defaults, hidden: ["private-id"], breakdown: "custom-id" },
    "Источник",
    "Метрика",
    { breakdown: "По категориям", series: { "private-id": "Продукты" } },
  );
  expect(custom[t.breakdown]).toBe("По категориям");
  expect(custom[t.platforms]).toBe("Скрыты: Продукты");
});
