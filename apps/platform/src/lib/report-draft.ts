import { msg } from "../i18n/ru";
export type ReportDraft = {
  metric: string;
  dimension: string;
  view: string;
  reportName: string;
};
export function readReportDraft(): ReportDraft {
  const defaults = {
    metric: "revenue",
    dimension: "market",
    view: "chart",
    reportName: msg("prodazhi_po_ploschadkam"),
  };
  try {
    const value = JSON.parse(
      localStorage.getItem("slimteam:lab:report") ?? "{}",
    );
    return {
      metric: ["revenue", "units"].includes(value.metric)
        ? value.metric
        : defaults.metric,
      dimension: ["market", "date"].includes(value.dimension)
        ? value.dimension
        : defaults.dimension,
      view: ["chart", "pivot", "kpi"].includes(value.view)
        ? value.view
        : defaults.view,
      reportName:
        typeof value.reportName === "string" && value.reportName.trim()
          ? value.reportName
          : defaults.reportName,
    };
  } catch {
    return defaults;
  }
}
