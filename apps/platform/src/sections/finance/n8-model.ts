import type { components } from "../../api/schema";
import { list, number, record, text, type PnlMonth } from "./model";
export type RuleInput = components["schemas"]["LabelRule"];
export type MonthArticle = components["schemas"]["PnlCustomInput"];
export function unknownArticles(value: unknown) {
  return list(value).map((item) => ({
    label: text(item.label, ""),
    // As written in the workbook; `label` stays the rule key.
    display: text(item.display_label, text(item.label, "")),
    direction: item.direction === "in" ? ("in" as const) : ("out" as const),
    source_id: typeof item.source_id === "string" ? item.source_id : null,
    count: number(item.count) ?? 0,
    amount: item.amount,
    version: number(item.version) ?? 0,
    task_id: text(item.task_id, ""),
    suggestion: record(item.suggestion),
  }));
}
export type UnknownArticle = ReturnType<typeof unknownArticles>[number];
export const articleKey = (item: UnknownArticle) =>
  JSON.stringify([item.source_id, item.direction, item.label]);
export function articleCatalog(value: unknown) {
  const data = record(value);
  return {
    items: list(data.items).map((item) => ({
      id: text(item.id, ""),
      name: text(item.name, ""),
      parent_code: text(item.parent_code, ""),
      active: item.active === true,
      version: number(item.version) ?? 1,
    })),
    parents: list(data.parents).map((item) => ({
      code: text(item.code, ""),
      label: text(item.label, ""),
      group: text(item.group, ""),
    })),
  };
}
export function monthlyArticles(month: PnlMonth): MonthArticle[] {
  return month.rows
    .filter((row) => row.code.startsWith("custom:"))
    .map((row) => {
      const custom = record(row.custom);
      return {
        article_id: row.code.slice(7),
        catalog_version: number(custom.catalog_version) ?? 1,
        effect: custom.effect === "additional" ? "additional" : "detail",
        amount: row.amount,
        source_note: text(custom.source_note, ""),
        verified: custom.verified === true,
        source_proof:
          typeof custom.source_proof === "string" ? custom.source_proof : null,
      };
    });
}
/** Union across compared months, preserving the parent → child order. */
export function pnlRows(months: PnlMonth[]) {
  const rows = new Map(
    months.flatMap((month) =>
      month.rows.map((row) => [row.code, row] as const),
    ),
  );
  const values = [...rows.values()];
  return values
    .filter((row) => !row.parent_code)
    .flatMap((row) => [
      row,
      ...values.filter((child) => child.parent_code === row.code),
    ]);
}
