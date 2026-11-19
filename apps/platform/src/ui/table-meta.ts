import type { ColumnDef, RowData } from "@tanstack/react-table";

/**
 * H18: how a table column is sized and wrapped.
 * - number / money / percent / date / code / actions shrink to their content
 *   and never wrap (numbers right-aligned with tabular figures);
 * - text shares the remaining width;
 * - longtext (comment, basis, reason, decision, note, description, product
 *   name) wraps fully, without a line clamp, from a readable minimum width.
 */
export type ColumnKind =
  | "number"
  | "money"
  | "percent"
  | "date"
  | "code"
  | "text"
  | "longtext"
  | "actions";

declare module "@tanstack/react-table" {
  // The flag also covers computed columns whose ids are dates or metric keys.
  interface ColumnMeta<TData extends RowData, TValue> {
    numeric?: boolean;
    label?: string;
    actions?: boolean;
    /** H18 column kind; inferred from the id, header and values when omitted. */
    kind?: ColumnKind;
    rowType?: TData;
    valueType?: TValue;
  }
}
const numericIds = new Set([
  "amount",
  "previous",
  "deviation",
  "change",
  "price",
  "cost",
  "stock",
  "quality",
  "revenue",
  "units",
  "margin",
  "value",
  "open_tasks",
  "overdue",
]);
export const NUMERIC_KINDS: ReadonlySet<ColumnKind> = new Set([
  "number",
  "money",
  "percent",
]);
/** Kinds that take the width of their content and never wrap. */
export const FIT_KINDS: ReadonlySet<ColumnKind> = new Set([
  "number",
  "money",
  "percent",
  "date",
  "code",
  "actions",
]);
// Unicode-aware word edges: \b does not see Cyrillic letters.
const word = (source: string) =>
  new RegExp(`(?<!\\p{L})(?:${source})(?!\\p{L})`, "iu");
const MONEY = /₽|(?<!\p{L})руб/iu;
const PERCENT = /%|(?<!\p{L})(?:доля|процент)/iu;
const COUNT = word(
  "шт\\.?|кол-во|количеств\\p{L}*|дн\\.?|дней|остат\\p{L}*|запас\\p{L}*",
);
const DATE = word(
  "дата|срок|когда|создан\\p{L}*|обновлен\\p{L}*|изменен\\p{L}*|день|период",
);
const CODE = word(
  "артикул\\p{L}*|sku|код|id|инн|кпп|бик|штрихкод|ean|barcode|nm ?id",
);
const LONG = word(
  "коммент\\p{L}*|основани\\p{L}*|причин\\p{L}*|решени\\p{L}*|описани\\p{L}*|примечани\\p{L}*|заметк\\p{L}*|пояснени\\p{L}*|назван\\p{L}*|наименовани\\p{L}*|товар\\p{L}*|предложени\\p{L}*|рекомендац\\p{L}*|подсказк\\p{L}*|текст\\p{L}*|вопрос\\p{L}*|отзыв\\p{L}*|сообщени\\p{L}*|задача|что сделать|суть|вывод\\p{L}*",
);
// Free text by its id; a bare name/title is the object's (product's) name, not «supplier_name».
const LONG_IDS =
  /(?:^|_)(?:note|notes|comment|basis|reason|decision|details|reference|description|text|message|suggestion|summary)$|^(?:name|title|product|product_name|sku_name)$/i;
const DATE_IDS = /(?:^|_)(?:date|day|at|on|due|since|until|period)$/i;
const CODE_IDS = /(?:^|_)(?:sku|code|article|barcode|inn|external_sku)$/i;

/** V25: a report measure `{value: "3340", …}` whose value is a finite number. */
export function isMeasure(sample: unknown) {
  if (!sample || typeof sample !== "object" || !("value" in sample)) return false;
  const value = (sample as { value: unknown }).value;
  return (typeof value === "number" || (typeof value === "string" && value.trim() !== "")) && Number.isFinite(Number(value));
}
/** The column's kind: explicit `meta.kind`, else inferred from id, header and a sample value. */
export function columnKind<T>(
  column: ColumnDef<T, unknown>,
  id: string,
  label = "",
  sample?: unknown,
): ColumnKind {
  const meta = column.meta;
  if (meta?.kind) return meta.kind;
  if (id === "actions" || meta?.actions) return "actions";
  const text = `${label}`;
  if (meta?.numeric !== false) {
    const numeric =
      meta?.numeric === true || numericIds.has(id) || typeof sample === "number" || isMeasure(sample);
    if (MONEY.test(text)) return "money";
    if (PERCENT.test(text) && (numeric || /%/.test(text))) return "percent";
    if (COUNT.test(text)) return "number";
    if (numeric) return "number";
  }
  if (DATE.test(text) || (!text && DATE_IDS.test(id))) return "date";
  if (CODE.test(text) || CODE_IDS.test(id)) return "code";
  if (LONG.test(text) || LONG_IDS.test(id)) return "longtext";
  return "text";
}
export function isNumericColumn<T>(
  column: ColumnDef<T, unknown>,
  id: string,
  value?: unknown,
) {
  if (column.meta?.kind) return NUMERIC_KINDS.has(column.meta.kind);
  return (
    column.meta?.numeric ?? (numericIds.has(id) || typeof value === "number")
  );
}
