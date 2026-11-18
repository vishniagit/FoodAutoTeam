import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me, SearchItem } from "../../shell/model";
import { Button, Card, EmptyState } from "../../ui/primitives";
import { State, response } from "../tables/shared";
import { marketplaceAnalytics as t } from "./marketplace-analytics-copy";
import { number } from "./marketplace-analytics-model";

export function UrgentMarketplace({
  me,
  go,
  select,
}: {
  me: Me;
  go: (path: string) => void;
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
  return (
    <Card title={t.urgent}>
      <State query={data} />
      {data.data && !data.data.items.length && (
        <EmptyState title={t.missing} reason={t.noUrgent} />
      )}
      {(data.data?.items.length ?? 0) > 0 && (
        <ul className="live-list">
          {data.data?.items.map((row) => (
            <li key={row.provider + row.identity} className="a16-urgent-row">
              {row.sku_id ? (
                <a
                  className="a16-product-link"
                  href={`/products/${encodeURIComponent(row.sku_id)}`}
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
                <span>{row.name}</span>
              )}
              <span>
                {t[row.provider]} · {number.format(row.quantity)} {t.units}
              </span>
            </li>
          ))}
        </ul>
      )}
      <Button
        onClick={() => go("/reports?tab=marketplaces&view=replenishment")}
      >
        {t.openReplenishment}
      </Button>
    </Card>
  );
}
