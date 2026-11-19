import { procurementText } from "../../i18n/procurement";
import { p20 } from "../../i18n/p20";
import { numeric, record, rows, text, type Row } from "../../ui/Operations";

export const procurementTabs = {
  shipments: p20.copy166,
  conditions: p20.copy167,
  parameters: p20.copy168,
  risks: p20.copy169,
  quarantine: p20.copy170,
  issues: p20.copy171,
} as const;
export type ProcurementTab =
  "orders" | "suppliers" | keyof typeof procurementTabs;
export type Draft = Record<string, string>;
export const today = () =>
  new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Moscow" });
export const number = (value: unknown, fallback = 0) =>
  numeric(value) ?? fallback;
export const options = (value: unknown) =>
  rows(value).map((r) => ({
    value: text(r.id),
    label: [r.code, r.name].filter(Boolean).join(" · "),
  }));
export function orderSeed(data: Row, selected: Row) {
  const sku = text(selected.sku_id ?? selected.id, "");
  const supplier = text(
    selected.supplier_id ??
      rows(data.primary).find((r) => r.sku_id === sku)?.supplier_id,
    "",
  );
  return {
    sku_id: sku || text(rows(data.products)[0]?.id, ""),
    supplier_id: supplier,
    quantity: text(selected.quantity, ""),
    unit_cost: text(
      selected.unit_cost ?? rows(data.prices).find(
        (r) => r.sku_id === sku && r.supplier_id === supplier,
      )?.unit_cost,
      "",
    ),
    expected_on: text(selected.expected_on, today()),
    note: "",
  };
}
export function quotePrice(data: Row, sku: string, supplier: string) {
  return text(
    rows(data.prices).find(
      (r) => r.sku_id === sku && r.supplier_id === supplier,
    )?.unit_cost,
    "",
  );
}
export function quantityProblem(quantity: string, conditions: Row) {
  const amount = numeric(quantity);
  if (amount === null || !Number.isSafeInteger(amount) || amount < 1)
    return p20.copy172;
  const minimum = numeric(conditions.moq),
    pack = numeric(conditions.pack_size ?? conditions.pack_units);
  if (minimum !== null && amount < minimum)
    return procurementText.minimum(minimum);
  if (pack !== null && pack > 0 && amount % pack !== 0)
    return procurementText.multiple(pack);
  return "";
}
export function receiptProblem(draft: Draft, order: Row) {
  const received = numeric(draft.received),
    defective = numeric(draft.defective);
  if (
    received === null ||
    defective === null ||
    !Number.isSafeInteger(received) ||
    !Number.isSafeInteger(defective) ||
    received < 1 ||
    defective < 0 ||
    defective > received
  )
    return p20.copy173;
  if (received > number(order.outstanding) && draft.close_order !== "true") return p20.copy174;
  if (draft.close_order !== "true" && received === number(order.outstanding))
    return p20.copy175;
  return "";
}
export const binding = (data: unknown) => {
  const value = record(record(data).binding);
  return Object.keys(record(value.binding)).length
    ? record(value.binding)
    : value;
};
export function saveBase64(value: unknown, fallback = p20.copy176) {
  const data = record(value),
    encoded = text(data.content_base64, "");
  if (!encoded) throw new Error(p20.copy177);
  const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
  saveBlob(
    new Blob([bytes], {
      type: text(
        data.mime_type,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      ),
    }),
    text(data.filename, fallback),
  );
}
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob),
    link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
/** A same-origin document supplied by the escaped server print template. */
export function printHtml(html: string, fallback: string) {
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob),
    frame = document.createElement("iframe");
  frame.hidden = true;
  frame.title = p20.copy045;
  const cleanup = () => {
    frame.remove();
    URL.revokeObjectURL(url);
  };
  const timer = setTimeout(cleanup, 60_000);
  frame.onload = () => {
    const target = frame.contentWindow;
    if (!target) {
      clearTimeout(timer);
      cleanup();
      saveBlob(blob, fallback);
      return;
    }
    target.addEventListener(
      "afterprint",
      () => {
        clearTimeout(timer);
        cleanup();
      },
      { once: true },
    );
    try {
      target.focus();
      target.print();
    } catch {
      clearTimeout(timer);
      cleanup();
      saveBlob(blob, fallback);
    }
  };
  frame.src = url;
  document.body.append(frame);
}
