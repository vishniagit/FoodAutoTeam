import { downloadWorkbook, saveFile } from "./WorkbookExport";
import { api } from "../api/client";
import { result } from "../shell/model";
import { charts as t } from "../i18n/charts";
import {
  csv,
  exportRows,
  isoDate,
  marker,
  type ChartSettings,
  type PreparedChart,
} from "./chart-model";
<<<<<<< HEAD
export const download = saveFile;
export function chartFilename(
  label: string,
  data: PreparedChart,
  extension: string,
) {
  const part = (value: string) =>
    value.replace(/[\\/:*?"<>|\s]+/g, "-").slice(0, 100);
  return (
    [t.fileSection, label, data.range?.join("_") ?? t.loaded]
      .map(part)
      .join("-") +
    "." +
    extension
||||||| d70083f
export function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob),
    link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function downloadCSV(data: PreparedChart) {
  download(
    new Blob([csv(data)], { type: "text/csv;charset=utf-8" }),
    "График.csv",
=======
export function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob),
    link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function chartFilename(
  data: PreparedChart,
  label: string,
  extension: string,
) {
  const name =
    label
      .replace(/[<>:"/\\|?*]/g, " ")
      .split("")
      .filter((ch) => ch.charCodeAt(0) >= 32)
      .join("")
      .trim()
      .slice(0, 100) || "График";
  const range =
    data.range && !name.includes(data.range[0].split("-").reverse().join("."))
      ? " " + data.range.join("—")
      : "";
  return name + range + "." + extension;
}
export function downloadCSV(data: PreparedChart, label = "График") {
  download(
    new Blob([csv(data)], { type: "text/csv;charset=utf-8" }),
    chartFilename(data, label, "csv"),
>>>>>>> platform/F6b
  );
}
export function downloadCSV(data: PreparedChart, label: string = t.export) {
  download(
    new Blob([csv(data)], { type: "text/csv;charset=utf-8" }),
    chartFilename(label, data, "csv"),
  );
}
type ExportLabels = { breakdown?: string; series?: Record<string, string> };
export function exportConditions(
  settings: ChartSettings,
  basis: string,
  label: string,
  labels: ExportLabels = {},
) {
  return {
    [t.source]: basis,
    [t.metric]: label,
    [t.period]: settings.period === "loaded" ? t.loaded : settings.period,
    [t.view]: t.views[settings.view],
    [t.grain]: t.grains[settings.grain],
    [t.mode]: t.modes[settings.mode],
    [t.compare]: t.comparisons[settings.compare],
    [t.breakdown]:
      labels.breakdown ?? (settings.breakdown === "top" ? t.top : t.original),
    [t.platforms]: settings.hidden.length
      ? `${t.hiddenSeries}: ${settings.hidden.map((id) => labels.series?.[id] ?? ({ wb: "WB", ozon: "Ozon", ym: "Яндекс Маркет" } as Record<string, string>)[id] ?? t.seriesFallback).join(", ")}`
      : t.allSeries,
  };
}
export async function downloadXLSX(
  data: PreparedChart,
  settings: ChartSettings,
  label: string,
  basis: string,
  labels: ExportLabels = {},
) {
  const rows = exportRows(data),
    dates = data.time && rows.every((row) => !!isoDate(String(row[0])));
  const response = await result(
    api.POST("/v3/charts/export", {
      body: {
        title: label,
        columns: [
          { title: t.date, kind: dates ? "date" : "text" },
          ...data.details.map((s) => ({
            title: s.label + " · " + data.detailUnit,
            kind:
              data.detailUnit === "₽"
                ? ("money" as const)
                : data.detailUnit === "%"
                  ? ("percent" as const)
                  : ("number" as const),
          })),
        ],
        rows,
        conditions: {
          ...exportConditions(settings, basis, label, labels),
          [t.period]: data.range
            ? data.range
                .map((v) => v.split("-").reverse().join("."))
                .join(" — ")
            : settings.period,
          [t.topCount]: String(settings.top),
          [t.zero]: settings.zero ? t.yes : t.no,
          [t.values]: data.incomplete ? t.incomplete : t.exportValues,
        },
      },
    }),
  );
<<<<<<< HEAD
  downloadWorkbook(response);
||||||| d70083f
  download(
    new Blob(
      [Uint8Array.from(atob(response.content_base64), (c) => c.charCodeAt(0))],
      {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      },
    ),
    response.filename,
  );
=======
  download(
    new Blob(
      [Uint8Array.from(atob(response.content_base64), (c) => c.charCodeAt(0))],
      {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      },
    ),
    chartFilename(data, label, "xlsx"),
  );
>>>>>>> platform/F6b
}
export async function downloadPNG(
  figure: HTMLElement,
  label: string,
  data: PreparedChart,
) {
  const source = figure.querySelector(".chart svg");
  if (!source) throw new Error(t.unavailable);
  const svg = source.cloneNode(true) as SVGElement;
  const width =
      Number(source.getAttribute("width")) ||
      source.getBoundingClientRect().width,
    height =
      Number(source.getAttribute("height")) ||
      source.getBoundingClientRect().height;
  const ns = "http://www.w3.org/2000/svg",
    root = document.createElementNS(ns, "svg"),
    css = getComputedStyle(document.documentElement);
  const exportHeight = height + 120 + data.details.length * 24;
  root.setAttribute("xmlns", ns);
  root.setAttribute("width", String(width));
  root.setAttribute("height", String(exportHeight));
  const background = document.createElementNS(ns, "rect");
  background.setAttribute("width", "100%");
  background.setAttribute("height", "100%");
  background.setAttribute("fill", css.getPropertyValue("--surface").trim());
  root.append(background);
  const text = (content: string, y: number) => {
    const node = document.createElementNS(ns, "text");
    node.setAttribute("x", "16");
    node.setAttribute("y", String(y));
    node.setAttribute("fill", css.getPropertyValue("--text").trim());
    node.setAttribute("font-size", "14");
    node.textContent = content;
    root.append(node);
  };
  text(label, 28);
  svg.setAttribute("y", "40");
  root.append(svg);
  data.details.forEach((s, i) =>
    text(`${marker(s.id)} ${s.label}`, height + 64 + i * 24),
  );
  if (data.incomplete)
    text(t.incomplete, height + 92 + data.details.length * 24);
  const url = URL.createObjectURL(
    new Blob([new XMLSerializer().serializeToString(root)], {
      type: "image/svg+xml;charset=utf-8",
    }),
  );
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = width * 2;
    canvas.height = exportHeight * 2;
    const context = canvas.getContext("2d");
    if (!context) throw new Error(t.error);
    context.scale(2, 2);
    context.drawImage(image, 0, 0);
    const blob = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (value) => (value ? resolve(value) : reject(new Error(t.error))),
        "image/png",
      ),
    );
<<<<<<< HEAD
    download(blob, chartFilename(label, data, "png"));
||||||| d70083f
    download(blob, "График.png");
=======
    download(blob, chartFilename(data, label, "png"));
>>>>>>> platform/F6b
  } finally {
    URL.revokeObjectURL(url);
  }
}
