import { AttentionMark } from "../../ui/Attention";
import { v25 } from "../../i18n/v25";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me, SearchItem } from "../../shell/model";
import { Card } from "../../ui/primitives";
import { DrillLink } from "../../experience/Navigation";
import { State, response } from "../tables/shared";
import { marketplaceAnalytics as t } from "./marketplace-analytics-copy";
import { number } from "./marketplace-analytics-model";

export function UrgentMarketplace({
  me,
  select,
}: {
  me: Me;
  go?: (path: string) => void;
  select: (item: SearchItem) => void;
}) {
  const data = useQuery({
    queryKey: ["platform", "marketplace-analytics", me.tenant_id, "urgent"],
    queryFn: () =>
      response(api.GET("/v3/reports/marketplace-analytics/urgent")),
    enabled: me.permissions.includes("marketplace_reports.read"),
    staleTime: 30_000,
  });
  if (!me.permissions.includes("marketplace_reports.read")) return null;
  // H17: list rows of the shared block format; «Открыть пополнение» is the footer link.
  return (
    <Card
      title={t.urgent}
      footer={
        <DrillLink
          href="/reports?tab=marketplaces&view=replenishment"
          title={t.openReplenishment}
        />
      }
    >
      <State query={data} />
      {data.data && !data.data.items.length && (
        <p className="muted">{t.noUrgent}</p>
      )}
      {(data.data?.items.length ?? 0) > 0 && (
        <ul className="block-list">
          {data.data?.items.map((row) => (
            <li key={row.provider + row.identity} className="block-row a16-urgent-row">
              <span className="block-row-text">
                {row.sku_id ? (
                  <a
                    className="a16-product-link"
                    href={`/products/${encodeURIComponent(row.sku_id)}`}
                    title={row.name}
                    onClick={(event) => {
                      if (
                        event.metaKey ||
                        event.ctrlKey ||
                        event.shiftKey ||
                        event.altKey
                      )
                        return;
                      event.preventDefault();
                      select({
                        id: row.sku_id!,
                        kind: "product",
                        title: row.name,
                      });
                    }}
                  >
                    {row.name}
                  </a>
                ) : (
                  <span title={row.name}>{row.name}</span>
                )}
                <small>
                  {t[row.provider]} · <AttentionMark level="critical">{v25.urgent}</AttentionMark>
                </small>
              </span>
              <span className="row-count">
                {number.format(row.quantity)} {t.units}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
