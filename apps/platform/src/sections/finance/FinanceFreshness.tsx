import type { components } from "../../api/schema";
import { useSourceHealth } from "../../explain/SourceFreshness";
import { f } from "./copy";
import { DrillLink } from "../../experience/Navigation";
import { date } from "../../lib/format";

type Source = components["schemas"]["StaleSource"]["source"];

const labels: Partial<Record<Source, string>> = {
  prices: "Цены площадок",
  sales: "Продажи",
  finance: "Финансовые отчёты",
  tonya: "Банковская выписка",
  unit_sheet: "Таблица себестоимости",
  fulfillment: "Данные фулфилмента",
};

export function FinanceFreshness({
  kinds,
  scope,
  providers,
}: {
  kinds: readonly Source[];
  scope: "finance" | "unit" | "changes";
  providers?: string[];
}) {
  const health = useSourceHealth(kinds.length > 0);
  const warnings = health.data?.stale_sources?.filter(
    (item) =>
      kinds.includes(item.source) &&
      (!item.provider ||
        !providers?.length ||
        providers.includes(item.provider)),
  );
  if (!warnings?.length) return null;
  const impact =
    scope === "unit"
      ? "Себестоимость, прибыль или маржа могут быть неполными."
      : scope === "changes"
        ? "Изменения выручки и маржи могут быть неполными."
        : "Суммы за период могут быть неполными.";
  return (
    <div className="explain-freshness" role="status">
      <ul className="explain-list">
        {warnings.map((item, index) => (
          <li key={`${item.provider}-${item.source}-${index}`}>
            {labels[item.source] ?? "Источник данных"}
            {item.provider ? ` · ${f.providers[item.provider]}` : ""}.{" "}
            {item.last_success_at
              ? `Последнее обновление ${date(item.last_success_at)}.`
              : "Успешная загрузка не зарегистрирована."}
          </li>
        ))}
      </ul>
      <p>
        {impact}{" "}
        <DrillLink
          href="/settings?tab=synchronizations"
          title="Проверить синхронизацию"
        />
      </p>
    </div>
  );
}
