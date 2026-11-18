import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { EmptyState } from "../../ui/primitives";
import { record, State } from "../../ui/Operations";
import { readFilters, tasksKey } from "../tasks/queries";
import { QuickCreate } from "../tasks/QuickCreate";
import { ShipmentForm } from "../supply/ProcurementOperations";
import { supplyKey } from "../supply/queries";
import { response } from "../tables/shared";
import { marketplaceAnalytics as t } from "./marketplace-analytics-copy";
import { replenishQty, type Row } from "./marketplace-analytics-model";

export default function MarketplaceAnalyticsActions({
  action,
  provider,
  me,
  close,
}: {
  action: { kind: "shipment" | "task"; row: Row };
  provider: "wb" | "ozon";
  me: Me;
  close: () => void;
}) {
  const people = useQuery({
    queryKey: [...tasksKey, "filters"],
    queryFn: readFilters,
    enabled: action.kind === "task",
  });
  const capabilities = useQuery({
    queryKey: [...supplyKey, "capabilities"],
    queryFn: () =>
      response(api.GET("/v3/supply/procurement/capabilities")).then(record),
    enabled: action.kind === "shipment",
  });
  if (action.kind === "task")
    return (
      <>
        <State query={people} />
        <QuickCreate
          me={me}
          people={people.data?.people ?? []}
          pending={!people.data}
          skuId={String(action.row.sku_id)}
          initialTitle={`${t.taskTitle} · ${action.row.name}`.slice(0, 190)}
          onCreated={close}
        />
      </>
    );
  const can = capabilities.data;
  if (!can) return <State query={capabilities} />;
  if (can.shipment_write !== true)
    return <EmptyState title={t.missing} reason={t.shipmentDenied} />;
  return (
    <ShipmentForm
      can={can}
      preview
      done={close}
      plan={{
        sku_id: action.row.sku_id,
        account_label: action.row.account_label,
        channel: t[provider],
        planned_units: replenishQty(action.row, provider),
        source_ref: `${t[provider]} · ${action.row.snapshot_date ?? t.latest}`,
        source_note: t.draftNote,
      }}
    />
  );
}
