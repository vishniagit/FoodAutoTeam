import { beforeEach, expect, it } from "vitest";
import { readReportDraft } from "./report-draft";
beforeEach(() => localStorage.clear());
it("restores the saved report and rejects corrupt or unsupported settings", () => {
  localStorage.setItem("slimteam:lab:report", "{");
  expect(readReportDraft().metric).toBe("revenue");
  localStorage.setItem(
    "slimteam:lab:report",
    JSON.stringify({
      metric: "units",
      dimension: "date",
      view: "pivot",
      reportName: "Продажи команды",
    }),
  );
  expect(readReportDraft()).toEqual({
    metric: "units",
    dimension: "date",
    view: "pivot",
    reportName: "Продажи команды",
  });
  localStorage.setItem(
    "slimteam:lab:report",
    JSON.stringify({
      metric: "admin",
      dimension: {},
      view: false,
      reportName: null,
    }),
  );
  expect(readReportDraft()).toEqual({
    metric: "revenue",
    dimension: "market",
    view: "chart",
    reportName: "Продажи по площадкам",
  });
});
