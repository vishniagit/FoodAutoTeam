import { f1 } from "./f1-copy";
import { DrillLink } from "../../experience/Navigation";
import { p20 } from "../../i18n/p20";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { record, text, type Row } from "../../ui/Operations";
import { ProcurementForm, type Field } from "./ProcurementForm";
import { number, receiptProblem } from "./procurement-model";
import { actionNames, Conditions } from "./ProcurementOrderComposer";

export function OrderAction({
  order,
  action,
  done,
}: {
  order: Row;
  action: string;
  done: () => void;
}) {
  const receive = action === "receive";
  const fields: Field[] = receive
    ? [
        {
          key: "received",
          label: p20.copy055,
          type: "number",
          min: 1,
          hint: f1.surplus,
        },
        { key: "defective", label: p20.copy056, type: "number", min: 0, help: "Брак входит в фактически принятое количество. Если из 100 принятых единиц 3 бракованные, укажите 100 и 3." },
        { key: "lot", label: p20.copy057 },
        { key: "expires_on", label: p20.copy058, type: "date" },
        { key: "close_order", label: p20.copy059, type: "checkbox" },
        { key: "quarantined", label: f1.quarantine, type: "checkbox" },
      ]
    : action === "reschedule"
      ? [{ key: "expected_on", label: p20.copy060, type: "date" }]
      : action === "refresh_conditions"
        ? [{ key: "quantity", label: p20.copy015, type: "number", min: 1 }]
        : [];
  return (
    <>
      <p>
        {text(order.sku_name)} · {text(order.supplier_name)}
      </p>
      {order.supplier_id && (
        <DrillLink
          href={`/supply?tab=suppliers&selected=${encodeURIComponent(text(order.supplier_id))}`}
          title={text(order.supplier_name)}
        />
      )}
      {order.sku_id && (
        <DrillLink
          href={`/products/${encodeURIComponent(text(order.sku_id))}`}
          title={text(order.sku_name)}
          object={{
            kind: "product",
            id: text(order.sku_id),
            title: text(order.sku_name),
          }}
        />
      )}
      <Conditions
        data={record(
          action === "refresh_conditions"
            ? order.conditions
            : order.conditions_basis,
        )}
      />
      <ProcurementForm
        initial={{
          received: text(order.outstanding),
          defective: "0",
          lot: "",
          expires_on: "",
          close_order: "true",
          quarantined: "false",
          expected_on: text(order.expected_on),
          note: "",
          quantity: text(order.quantity),
        }}
        fields={[
          ...fields,
          {
            key: "note",
            label: p20.copy061,
            type: "textarea",
            required: ["reschedule", "cancel"].includes(action),
          },
        ]}
        validate={receive ? (v) => receiptProblem(v, order) : undefined}
        submit={(v) =>
          receive
            ? result(
                api.POST("/v3/supply/procurement/orders/{identity}/receipt", {
                  params: { path: { identity: text(order.id) } },
                  body: {
                    version: number(order.version),
                    received: Number(v.received),
                    defective: Number(v.defective),
                    expires_on: v.expires_on,
                    lot: v.lot,
                    note: v.note,
                    close_order: v.close_order === "true",
                    quarantined: v.quarantined === "true",
                  },
                }),
              )
            : result(
                api.PATCH("/v3/supply/procurement/orders/{identity}", {
                  params: { path: { identity: text(order.id) } },
                  body: {
                    version: number(order.version),
                    action: action as
                      | "approve"
                      | "ship"
                      | "cancel"
                      | "reschedule"
                      | "refresh_conditions",
                    expected_on:
                      action === "reschedule" ? v.expected_on : undefined,
                    quantity:
                      action === "refresh_conditions"
                        ? Number(v.quantity)
                        : undefined,
                    conditions_fingerprint: [
                      "approve",
                      "refresh_conditions",
                    ].includes(action)
                      ? text(record(order.conditions).fingerprint, "")
                      : undefined,
                    note: v.note,
                  },
                }),
              )
        }
        done={done}
        label={actionNames[action]}
      />
    </>
  );
}
