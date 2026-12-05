import { terms } from "./terms";

const states: Record<string, string> = {
  draft: "Черновик",
  review: terms.approval.label,
  pending: terms.approval.label,
  approved: "Согласован",
  rejected: "Отклонён",
  signed: "Подписан",
  submitted: "Отправлен на согласование",
  submit: "Отправлен на согласование",
  approve: "Одобрено",
  reject: "Отклонено",
  sign: "Подписание",
  created: "Создан",
  edited: "Изменён",
  executed: "Исполнен",
  invalidated: "Требует нового согласования",
  cancelled: "Отменён",
  received: "Принят",
  in_transit: terms.supplierTransit.label,
  updated: "Обновлён",
  discovery_import: "Добавлен из исследования",
  finalized: "Зафиксирована",
};
export const procurementStatus = (value: unknown) =>
  typeof value === "string"
    ? (states[value] ?? "Статус не указан")
    : "Статус не указан";
export const procurementText = {
  minimum: (value: number) => `Минимальная партия: ${value} шт.`,
  multiple: (value: number) => `Количество должно быть кратно ${value} шт.`,
  orderFile: (identity: string) => `Заказ-${identity}.html`,
  approvalTitle: (name: string) => `Согласовать заказ ${name}`,
  confirmStatus: (status: string) => `Подтвердить: ${status}`,
  deviationTitle: (index: number) => `Замечание ${index}`,
};
