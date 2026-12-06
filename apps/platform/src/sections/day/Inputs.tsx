import { ChevronRight } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { DrillLink } from "../../experience/Navigation";
import { result } from "../../api/result";
import { QueryState } from "../../shell/Screens";
import { Card } from "../../ui/primitives";
import { InputAction, InputTemplate } from "../../ui/QuickInputActions";

const inputsTitle = "Нужно заполнить";

const format = new Intl.NumberFormat("ru-RU");
const days = new Intl.PluralRules("ru-RU");
const dayLabels = { one: "день", few: "дня", many: "дней", other: "дня", zero: "дней", two: "дня" };

const labels: Record<components["schemas"]["MyDayInput"]["key"], string> = {
  overdue_tasks: "Мои просроченные задачи",
  task_approvals: "Задачи на моём согласовании",
  expense_review: "Неразобранные расходы",
  source_review: "Строки финансовых источников на разборе",
  missing_costs: "Товары без себестоимости",
  month_close: "Месяц пора закрыть",
  expense_approvals: "Заявки на расходы на моём согласовании",
  order_approvals: "Заказы поставщикам на согласовании",
  procurement_parameters: "Товары без параметров закупки",
  fulfillment_articles: "Несвязанные артикулы фулфилмента",
  unanswered_feedback: "Отзывы и вопросы без ответа",
  autopilot_queue: "Очередь решений Автопилота",
  unlinked_cards: "Карточки площадок без товара",
  bank_statement_stale: "Выписка не загружалась",
};

export default function Inputs({
  me,
}: {
  me: Pick<components["schemas"]["Me"], "tenant_id" | "id" | "permissions">;
}) {
  const query = useQuery({
    queryKey: [
      "platform",
      "myday",
      "inputs",
      me.tenant_id,
      me.id,
      me.permissions,
    ],
    queryFn: ({ signal }) => result(api.GET("/v3/myday/inputs", { signal })),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
  return (
    <Card title={inputsTitle} className="day-inputs" blockMenu={{ align: "end" }}>
      <QueryState query={query} />
      {query.data?.items.length === 0 && <p className="muted">Всё заполнено</p>}
      {!!query.data?.items.length && (
        <ul className="day-input-list">
          {query.data.items.map((item, index) => {
            const target =
              item.key === "procurement_parameters"
                ? "procurement"
                : item.key === "missing_costs"
                  ? "costs"
                  : undefined;
            return (
              <li key={item.key + index}>
                <DrillLink href={item.href} title={labels[item.key]}>
                  <span>{labels[item.key]}{item.key === "bank_statement_stale"
                    ? ` ${format.format(item.count)} ${dayLabels[days.select(item.count)]} · ${item.detail}`
                    : ""}</span>
                  <span className="number-ink day-input-count">
                    {item.key !== "bank_statement_stale" && format.format(item.count)}
                    <ChevronRight size={16} aria-hidden="true" />
                  </span>
                </DrillLink>
                {target && (
                  <div className="toolbar in1-controls day-input-actions">
                    <InputTemplate target={target} />
                    <InputAction target={target} fromHome />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
