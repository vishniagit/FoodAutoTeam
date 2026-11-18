import { createContext } from "react";
import type { BlockDescription } from "../experience/block-catalog";
import type { PinnedBlock } from "../experience/blocks";
export type BlockEvidence = {
  filters?: Record<string, unknown>;
  complete?: boolean;
  issues?: unknown;
  reason?: unknown;
  basis?: unknown;
  source?: unknown;
  calculation?: unknown;
  notes?: unknown;
  period?: string;
};
export type BlockContext = {
  block?: BlockDescription;
  evidence?: BlockEvidence;
  hide?: () => void;
  pin?: PinnedBlock;
  /** H17: collapsing is a «⋯» item of the block header, not a link above the card. */
  collapse?: { collapsed: boolean; toggle: () => void };
};
export const BlockScope = createContext<BlockContext>({});
export const blockCopy = {
  menu: "Действия блока",
  detail: "Открыть подробно",
  how: "Как считается",
  what: "Что это за блок",
  copyValue: "Скопировать значение",
  copyTable: "Скопировать таблицу",
  download: "Скачать",
  task: "Создать задачу по блоку",
  ai: "Спросить ИИ об этом блоке",
  hide: "Скрыть блок",
  collapse: "Свернуть блок",
  expand: "Развернуть блок",
  source: "Открыть источник",
  full: "Полные данные",
  partial: "Предварительно: не хватает",
  unknown: "Полнота не подтверждена сервером",
  noReason: "подтверждения исходных данных",
  basis: "Основание из ответа сервера",
  purpose: "Простыми словами",
  refresh: "Обновление",
  copied: "Скопировано",
  failed: "Не удалось выполнить действие. Повторите попытку.",
  taskTitle: "Новая задача",
  title: "Название задачи",
  create: "Создать задачу",
  created: "Задача создана",
  screen: "Экран",
  period: "Период",
  current: "Текущий период экрана",
  shown: "Показанные значения",
  filters: "Фильтры",
  noFilters: "Без дополнительных фильтров",
  discuss: "Помоги разобраться в этом блоке",
  taskPrefix: "Разобрать:",
} as const;
export function evidenceText(value: unknown): string[] {
  if (typeof value === "string" || typeof value === "number")
    return [String(value)];
  if (Array.isArray(value)) return value.flatMap(evidenceText);
  if (value && typeof value === "object") {
    const row = value as Record<string, unknown>;
    return ["label", "title", "description", "reason", "note", "text"].flatMap(
      (key) => evidenceText(row[key]),
    );
  }
  return [];
}
/** Copy/AI use rendered text only; hidden/inert content and controls are excluded. */
export function shownText(root: HTMLElement, includeButtons = false): string {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const rows: string[] = [];
  while (walker.nextNode()) {
    const node = walker.currentNode,
      parent = node.parentElement;
    if (
      !parent ||
      parent.closest(
        "[hidden],[inert],.sr-only,[data-block-control],input,textarea,select,script,style",
      ) ||
      (parent.closest('[aria-hidden="true"]') &&
        !parent
          .closest('[aria-hidden="true"]')
          ?.classList.contains("number-ink")) ||
      (!includeButtons && parent.closest("button"))
    )
      continue;
    let visible = true;
    for (
      let el: HTMLElement | null = parent;
      el && root.contains(el);
      el = el.parentElement
    ) {
      const css = getComputedStyle(el);
      if (
        css.display === "none" ||
        css.visibility === "hidden" ||
        css.opacity === "0"
      ) {
        visible = false;
        break;
      }
    }
    if (visible && node.textContent?.trim()) rows.push(node.textContent.trim());
  }
  return rows.join(" · ");
}
export function tableTSV(table: HTMLTableElement) {
  return Array.from(table.rows)
    .filter((row) => !row.closest('[hidden],[inert],[aria-hidden="true"]'))
    .map((row) =>
      Array.from(row.cells)
        .map((cell) =>
          shownText(cell, cell.tagName === "TH").replace(/[\t\r\n]+/g, " "),
        )
        .join("\t"),
    )
    .join("\n");
}
export function periodLabel(address: string) {
  const url = new URL(address, "https://platform.invalid");
  const format = (day: string) =>
    /^(\d{4})-(\d{2})-(\d{2})$/.test(day)
      ? day.split("-").reverse().join(".")
      : day;
  const month = url.searchParams.get("month");
  if (month) return month.replace(/^(\d{4})-(\d{2})$/, "$2.$1");
  const range = url.searchParams.get("period");
  if (range && /^\d{4}-\d{2}-\d{2}:\d{4}-\d{2}-\d{2}$/.test(range))
    return range.split(":").map(format).join(" — ");
  const from = url.searchParams.get("from") || url.searchParams.get("since");
  const to = url.searchParams.get("to") || url.searchParams.get("until");
  return from || to
    ? [from, to]
        .filter((v): v is string => !!v)
        .map(format)
        .join(" — ")
    : blockCopy.current;
}
export function detailAddress(
  href: string,
  address: string,
  filters?: Record<string, unknown>,
) {
  const target = new URL(href, "https://platform.invalid"),
    current = new URL(address, target);
  for (const [key, value] of Object.entries(filters ?? {})) {
    if (
      (typeof value === "string" || typeof value === "number") &&
      !current.searchParams.has(key)
    )
      current.searchParams.set(key, String(value));
  }
  // Only screen filters, never credentials or unrelated query parameters.
  for (const [key, value] of current.searchParams)
    if (
      /^(from|to|since|until|month|period|provider|category|sku|sku_id|compare|q|brand|status|warehouse|stock_level|abc)$/.test(
        key,
      ) &&
      !target.searchParams.has(key)
    )
      target.searchParams.set(key, value);
  return target.pathname + target.search + target.hash;
}

/** Only explanatory server fields, never a serialized response or hidden cell values. */
export function responseEvidence(
  value: unknown,
  period?: string,
): BlockEvidence {
  const flags: boolean[] = [],
    reasons: string[] = [],
    basis: string[] = [],
    sources: string[] = [],
    calculations: string[] = [],
    notes: string[] = [];
  function visit(value: unknown, depth: number) {
    if (!value || typeof value !== "object" || depth > 7) return;
    if (Array.isArray(value)) {
      value.forEach((row) => visit(row, depth + 1));
      return;
    }
    for (const [key, item] of Object.entries(value)) {
      if (key === "complete" && typeof item === "boolean") flags.push(item);
      const target =
        key === "issues" || key === "reason"
          ? reasons
          : key === "basis"
            ? basis
            : key === "source"
              ? sources
              : key === "calculation" || key === "formula"
                ? calculations
                : key === "notes"
                  ? notes
                  : undefined;
      if (target) target.push(...evidenceText(item));
      if (typeof item === "object") visit(item, depth + 1);
    }
  }
  visit(value, 0);
  const unique = (rows: string[]) => [...new Set(rows)].slice(0, 30);
  if (!period && value && typeof value === "object" && !Array.isArray(value)) {
    const row = value as Record<string, unknown>;
    const raw = row.period ?? row;
    if (raw && typeof raw === "object") {
      const range = raw as Record<string, unknown>;
      if (typeof range.since === "string" && typeof range.until === "string")
        period = periodLabel(`/home?period=${range.since}:${range.until}`);
    }
    if (!period && typeof row.month === "string")
      period = periodLabel(`/finance?month=${row.month}`);
    if (!period && row.sales) period = responseEvidence(row.sales).period;
  }
  return {
    complete: flags.length ? flags.every(Boolean) : undefined,
    issues: unique(reasons),
    basis: unique(basis),
    source: unique(sources),
    calculation: unique(calculations),
    notes: unique(notes),
    period,
  };
}
