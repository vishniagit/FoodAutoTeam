import type { components } from "../../api/schema";
import type { ExplainRequest } from "../../explain/model";

export type Audit = components["schemas"]["CardAudit"];
export type AuditItem = components["schemas"]["AuditCheck"];
export type AuditGroup = AuditItem["group"];
export type AuditProvider = AuditItem["provider"];

export const groups: Record<AuditGroup, string> = {
  content: "Контент",
  search: "Поиск",
  feedback: "Отзывы и рейтинг",
  economics: "Цена и экономика",
  stock: "Остатки",
  funnel: "Воронка",
  ads: "Реклама и ставки",
};

export const auditCopy = {
  tab: "Аудит",
  registry: "Аудит карточек",
  score: "Оценка карточки, из 100",
  errors: "Ошибки",
  warnings: "Предупреждения",
  impact: "Деньги под риском",
  sku: "Товар",
  provider: "Площадка",
  category: "Предмет или категория",
  group: "Группа проверки",
  sort: "Сортировка",
  impactSort: "По сумме под риском",
  scoreSort: "Сначала низкая оценка",
  scoreDesc: "Сначала высокая оценка",
  allProviders: "Все площадки",
  allCategories: "Все категории",
  allGroups: "Все группы",
  onlyErrors: "Только с ошибками",
  main: "Главная проблема",
  noIssues: "Отклонений не найдено",
  noData: "Нет данных",
  notConfigured: (count: number) => `Не настроено: ${count}`,
  lowCoverage: "Оценка по неполным данным",
  configure: "Открыть настройку",
  marginTarget: "Настроить цель маржи",
  absentImpact: "Сумма не рассчитана. Для оценки нужны подтверждённые данные о продажах, остатках или себестоимости.",
  fix: "Исправить",
  createTask: "Создать задачу",
  taskCreated: "Задача создана",
  taskExists: "Задача уже открыта",
  taskError: "Не удалось создать задачу",
  openTask: "Открыть задачу",
  previous: "Назад",
  next: "Далее",
  empty: "По выбранным фильтрам нет карточек.",
  period: "Период проверки",
  defaultDays: (days?: number) => days ? `${days} дней (из настроек)` : "Период из настроек",
  scoreHint: "Выше — лучше. Из 100 вычитаются штрафы за ошибки и предупреждения по каждой группе проверок.",
  days: (days: number) => `${days} дн.`,
  count: (total: number, attention: number) => `Карточек ${total} · Требует внимания ${attention}`,
  coverage: (checked: number, missing: number) => `Проверено ${checked} из ${checked + missing}`,
  statuses: { ok: "В порядке", warning: "Предупреждение", error: "Ошибка", no_data: "Нет данных", not_configured: "Не настроено" },
};

export function auditExplanation(audit: Audit, metric: "score" | "impact_rub"): ExplainRequest {
  return { source: "card_audit", metric, period: audit.period, filters: { sku: audit.sku_id } };
}

export function auditHref(id: string, provider: AuditProvider, days?: number) {
  const params = new URLSearchParams({ tab: "audit", auditProvider: provider });
  if (days !== undefined) params.set("auditDays", String(days));
  return `/products/${encodeURIComponent(id)}?${params}`;
}

export function auditSection(items: AuditItem[], group: AuditGroup, provider: string) {
  const matches = items.filter(item => item.group === group && (provider === "all" || provider === item.provider));
  return {
    measured: matches.filter(item => item.status !== "no_data" && item.status !== "not_configured"),
    missing: matches.filter(item => item.status === "no_data"),
    unconfigured: matches.filter(item => item.status === "not_configured"),
  };
}
