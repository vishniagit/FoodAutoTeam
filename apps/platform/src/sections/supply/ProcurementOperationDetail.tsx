import { p20 } from "../../i18n/p20";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Value, rows, text, type Row } from "../../ui/Operations";
import { ProcurementForm } from "./ProcurementForm";
import { number } from "./procurement-model";
import { type Tab } from "./ProcurementOperations";
import { ShipmentForm, ShipmentDetail } from "./ProcurementShipments";
import { ParameterForm, ConditionForm } from "./ProcurementConditions";
import { RiskForm, IssueForm } from "./ProcurementRisk";

export function Operation({
  tab,
  action,
  row,
  can,
  done,
}: {
  tab: Tab;
  action: string;
  row: Row;
  can: Row;
  done: () => void;
}) {
  if (tab === "shipments")
    return action === "create" ? (
      <ShipmentForm can={can} done={done} />
    ) : (
      <ShipmentDetail identity={text(row.id)} can={can} done={done} />
    );
  if (tab === "conditions")
    return <ConditionForm row={row} can={can} done={done} />;
  if (tab === "parameters")
    return <ParameterForm row={row} can={can} done={done} />;
  if (tab === "risks") return <RiskForm row={row} can={can} done={done} />;
  if (tab === "issues")
    return action === "create" ? (
      <IssueForm can={can} done={done} />
    ) : (
      <>
        <p>
          {text(row.reference)} · {text(row.purpose)}
        </p>
        <Value value={row.quantity} /> {p20.copy070}
        <pre className="p20-prose">
          {rows(row.allocations)
            .map(
              (r) => `${text(r.lot ?? r.receipt_id)} · ${text(r.quantity)}${p20.copy070}`,
            )
            .join("\n")}
        </pre>
      </>
    );
  if (action === "quarantine")
    return (
      <ProcurementForm
        initial={{ reason: "" }}
        fields={[
          {
            key: "reason",
            label: p20.copy162,
            type: "textarea",
            required: true,
          },
        ]}
        submit={(v) =>
          result(
            api.PUT(
              "/v3/supply/procurement/inventory/lots/{receipt_id}/quarantine",
              {
                params: { path: { receipt_id: text(row.id) } },
                body: {
                  version: number(row.version),
                  active: !row.quarantined,
                  reason: v.reason,
                },
              },
            ),
          )
        }
        done={done}
      />
    );
  if (action === "dispose")
    return (
      <ProcurementForm
        initial={{
          reference: "",
          quantity: text(row.remaining),
          reason: "",
          disposition: "destruction",
        }}
        fields={[
          { key: "reference", label: p20.copy258 },
          {
            key: "quantity",
            label: p20.copy015,
            type: "number",
            min: 1,
            max: number(row.remaining),
          },
          {
            key: "reason",
            label: p20.copy259,
            type: "textarea",
            required: true,
          },
          {
            key: "disposition",
            label: p20.copy260,
            options: [
              { value: "destruction", label: p20.copy261 },
              { value: "supplier_return", label: p20.copy262 },
              { value: "other", label: p20.copy263 },
            ],
          },
        ]}
        submit={(v) =>
          result(
            api.POST("/v3/supply/procurement/inventory/disposals", {
              body: {
                reference: v.reference,
                quantity: Number(v.quantity),
                receipt_id: text(row.id),
                receipt_version: number(row.version),
                reason: v.reason,
                disposition: v.disposition as
                  "destruction" | "supplier_return" | "other",
              },
            }),
          )
        }
        done={done}
        label={p20.copy264}
      />
    );
  return (
    <ProcurementForm
      initial={{ reason: "", execution_reference: "" }}
      fields={[
        { key: "reason", label: p20.copy265, type: "textarea", required: true },
        ...(action === "execute"
          ? [{ key: "execution_reference", label: p20.copy266 }]
          : []),
      ]}
      submit={(v) =>
        result(
          api.PATCH(
            "/v3/supply/procurement/inventory/disposals/{disposal_id}",
            {
              params: { path: { disposal_id: text(row.id) } },
              body: {
                version: number(row.version),
                action: action as "approve" | "reject" | "execute",
                reason: v.reason,
                execution_reference: v.execution_reference,
              },
            },
          ),
        )
      }
      done={done}
    />
  );
}
