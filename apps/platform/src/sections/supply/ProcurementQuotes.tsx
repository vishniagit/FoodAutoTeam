import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, Select } from "../../ui/primitives";
import {
  DateValue,
  State,
  Value,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { ProcurementForm, type Field } from "./ProcurementForm";
import { options, today } from "./procurement-model";
import { supplyKey } from "./queries";

export default function SupplierQuotePanel({
  supplier,
  canWrite,
}: {
  supplier: Row;
  canWrite: boolean;
}) {
  const [create, setCreate] = useState(false),
    [rfq, setRfq] = useState(false),
    [sku, setSku] = useState(text(rows(supplier.products)[0]?.id, ""));
  const query = useQuery({
    queryKey: [...supplyKey, "rfq", supplier.id, sku],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/suppliers/{identity}/rfq", {
          params: {
            path: { identity: text(supplier.id) },
            query: { sku_id: sku },
          },
          signal,
        }),
      ),
    enabled: rfq && !!sku,
  });
  return (
    <div className="stack p20-form">
      <div className="row-between p12-wrap">
        <h3>{p20.copy181}</h3>
        {canWrite && (
          <Button onClick={() => setCreate(!create)}>{p20.copy182}</Button>
        )}
        {options(supplier.products).length > 0 && (
          <Button onClick={() => setRfq(!rfq)}>{p20.copy183}</Button>
        )}
      </div>
      {rows(supplier.quotes).map((r) => (
        <Card key={text(r.id)} title={text(r.sku_name)}>
          <p>
            {text(r.sku_code)} · <Value value={r.quantity} /> {p20.copy020}
            <Value value={r.unit_price} /> {text(r.currency)}
          </p>
          <p>
            {p20.copy184}
            <Value value={r.tco_rub} currency /> {p20.copy185}
            <Value value={r.unit_tco} currency />
          </p>
          <p>
            {p20.copy186}
            <Value value={r.exchange_rate} /> ·{" "}
            <DateValue value={r.rate_date} />
          </p>
          <p>{text(r.source)}</p>
        </Card>
      ))}
      {!rows(supplier.quotes).length && <p className="muted">{p20.copy187}</p>}
      {rfq && (
        <Card title={p20.copy188}>
          <Select
            label={p20.copy189}
            value={sku}
            options={options(supplier.products)}
            onChange={setSku}
          />
          <State query={query} />
          {query.data && (
            <>
              <p className="p20-prose">{text(query.data.text)}</p>
              <p className="muted">{p20.copy190}</p>
            </>
          )}
        </Card>
      )}
      {create && (
        <QuoteForm supplier={supplier} done={() => setCreate(false)} />
      )}
    </div>
  );
}
function QuoteForm({ supplier, done }: { supplier: Row; done: () => void }) {
  const costs = {
    shipping: p20.copy147,
    duties: p20.copy191,
    tax: p20.copy192,
    certification: p20.copy193,
  };
  return (
    <Card title={p20.copy194}>
      <ProcurementForm
        initial={{
          sku_id: text(rows(supplier.products)[0]?.id, ""),
          quantity: "",
          unit_price: "",
          shipping: "0",
          duties: "0",
          tax: "0",
          certification: "0",
          currency: "RUB",
          exchange_rate: "1",
          rate_date: today(),
          source: "",
        }}
        fields={[
          {
            key: "sku_id",
            label: p20.copy024,
            options: options(supplier.products),
          },
          { key: "quantity", label: p20.copy015, type: "number", min: 1 },
          {
            key: "unit_price",
            label: p20.copy195,
            type: "number",
            step: "0.01",
            min: 0.01,
          },
          ...Object.entries(costs).map(([key, label]): Field => ({
            key,
            label,
            type: "number",
            min: 0,
            step: "0.01",
          })),
          {
            key: "currency",
            label: p20.copy196,
            options: ["RUB", "USD", "CNY", "EUR"].map((value) => ({
              value,
              label: value,
            })),
          },
          {
            key: "exchange_rate",
            label: p20.copy197,
            type: "number",
            step: "0.000001",
            min: 0.000001,
          },
          { key: "rate_date", label: p20.copy198, type: "date" },
          {
            key: "source",
            label: p20.copy199,
            type: "textarea",
            required: true,
          },
        ]}
        validate={(v) =>
          !v.sku_id
            ? p20.copy200
            : v.currency === "RUB" && Number(v.exchange_rate) !== 1
              ? p20.copy201
              : ""
        }
        submit={(v) =>
          result(
            api.POST("/v3/supply/procurement/supplier-quotes", {
              body: {
                supplier_id: text(supplier.id),
                sku_id: v.sku_id,
                quantity: Number(v.quantity),
                unit_price: v.unit_price,
                shipping: v.shipping,
                duties: v.duties,
                tax: v.tax,
                certification: v.certification,
                currency: v.currency as "RUB" | "USD" | "CNY" | "EUR",
                exchange_rate: v.exchange_rate,
                rate_date: v.rate_date,
                source: v.source,
              },
            }),
          )
        }
        done={done}
        label={p20.copy202}
      />
    </Card>
  );
}
