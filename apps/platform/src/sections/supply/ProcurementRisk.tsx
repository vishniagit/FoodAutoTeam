import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, EmptyState, Input } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { DateValue, Failure, State, Value, record, rows, text, type Row } from "../../ui/Operations";
import { Fields, ProcurementForm } from "./ProcurementForm";
import { number, options, type Draft } from "./procurement-model";
import { supplyKey } from "./queries";

const riskStates: Record<string, string> = {
  insufficient_data: p20.copy314,
  shortage_risk: p20.copy315,
  no_shortage_in_horizon: p20.copy316,
};

const riskReasons: Record<string, string> = {
  incoming_source_limit_exceeded: p20.copy317,
  receipt_source_limit_exceeded: p20.copy318,
  forecast_demand_limit_exceeded: p20.copy319,
  unsupported_source_date: p20.copy320,
  unsupported_available_stock_quantity: p20.copy321,
  unsupported_incoming_quantity: p20.copy322,
  unsupported_target_quantity: p20.copy323,
  target_order_not_confirmed: p20.copy324,
  target_order_no_remaining_units: p20.copy325,
  invalid_aggregate_demand_source: p20.copy326,
  source_row_limit_exceeded: p20.copy327,
  source_bytes_limit_exceeded: p20.copy328,
  invalid_source_values: p20.copy329,
  unknown_available_stock: p20.copy330,
  stock_snapshot_date_mismatch: p20.copy331,
  inconsistent_registered_stock: p20.copy332,
  forecast_snapshot_date_mismatch: p20.copy333,
  stale_forecast_source: p20.copy334,
  unreliable_demand_basis: p20.copy335,
  original_arrival_before_projection: p20.copy336,
  delayed_arrival_outside_forecast_horizon: p20.copy337,
  missing_daily_demand: p20.copy338,
  unknown_daily_demand: p20.copy339,
  confirmed_incoming_before_projection: p20.copy340,
  forecast_not_current: p20.copy341,
  forecast_unreliable: p20.copy342,
  forecast_missing_dates: p20.copy343,
  forecast_unknown_demand: p20.copy344,
  stock_unknown: p20.copy345,
  stock_not_current: p20.copy346,
  stock_inconsistent: p20.copy347,
  incoming_limit_exceeded: p20.copy348,
  no_saved_daily_forecast: p20.copy349,
};

function RiskView({ data }: { data: Row }) {
  const value = record(data.result);
  return (
    <section aria-label={p20.copy350}>
      <h3>{riskStates[text(value.state ?? data.state)] ?? p20.copy351}</h3>
      <p>
        {p20.copy352}
        <DateValue value={value.as_of} /> — <DateValue value={value.until} />
      </p>
      {Array.isArray(value.reasons) &&
        value.reasons.map((reason, index) => (
          <p key={index}>{riskReasons[text(reason)] ?? p20.copy353}</p>
        ))}
      <p>
        {p20.copy354}
        <Value value={value.additional_unmet_units} reason={p20.copy355} />{" "}
        {p20.copy070}
      </p>
      <p className="muted">{p20.copy356}</p>
      <RiskProjection title={p20.copy357} data={record(value.baseline)} />
      <RiskProjection title={p20.copy060} data={record(value.delayed)} />
    </section>
  );
}

function RiskProjection({ title, data }: { title: string; data: Row }) {
  return (
    <div>
      <h4>{title}</h4>
      {Object.keys(data).length ? (
        <dl className="p20-facts">
          <dt>{p20.copy358}</dt>
          <dd>
            {data.first_shortage_on ? (
              <DateValue value={data.first_shortage_on} />
            ) : (
              p20.copy359
            )}
          </dd>
          <dt>{p20.copy360}</dt>
          <dd>
            <Value value={data.shortage_days} />
          </dd>
          <dt>{p20.copy361}</dt>
          <dd>
            <Value value={data.total_unmet_units} />
          </dd>
        </dl>
      ) : (
        <p className="muted">{p20.copy362}</p>
      )}
    </div>
  );
}

export function RiskForm({
  row,
  can,
  done,
}: {
  row: Row;
  can: Row;
  done: () => void;
}) {
  const [expected, setExpected] = useState(""),
    [horizon, setHorizon] = useState("84");
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/procurement/risks/{order_id}/preview", {
          params: { path: { order_id: text(row.id) } },
          body: {
            version: number(row.version),
            expected_on: expected,
            horizon_days: Number(horizon),
          },
        }),
      ).then(record),
  });
  const data = preview.data ?? {};
  const valid =
    expected > text(row.expected_on) &&
    Number.isInteger(Number(horizon)) &&
    Number(horizon) >= 1 &&
    Number(horizon) <= 84;
  return (
    <div className="stack p20-form">
      <p>
        {text(row.sku_name)} · {text(row.supplier_name)}
      </p>
      <p>
        {p20.copy363}
        <DateValue value={row.expected_on} />
      </p>
      <PeriodPicker
        mode="date"
        label={p20.copy364}
        value={expected}
        onChange={(value) => {
          setExpected(value);
          preview.reset();
        }}
        required
      />
      <Input
        label={p20.copy365}
        type="number"
        min={1}
        max={84}
        value={horizon}
        onChange={(e) => {
          setHorizon(e.target.value);
          preview.reset();
        }}
      />
      {expected && expected <= text(row.expected_on) && (
        <p role="status">{p20.copy366}</p>
      )}
      <Button
        disabled={!valid || preview.isPending}
        onClick={() => preview.mutate()}
      >
        {p20.copy367}
      </Button>
      <Failure error={preview.error} />
      {preview.data && (
        <>
          <RiskView data={data} />
          {can.risk_write === true && (
            <ProcurementForm
              fields={[]}
              initial={{}}
              submit={() =>
                result(
                  api.POST("/v3/supply/procurement/risks/{order_id}/record", {
                    params: { path: { order_id: text(row.id) } },
                    body: {
                      version: number(row.version),
                      expected_on: expected,
                      horizon_days: Number(horizon),
                      preview_hash: text(data.preview_hash),
                      business_date: text(data.business_date),
                    },
                  }),
                )
              }
              done={done}
              label={p20.copy368}
            />
          )}
        </>
      )}
      <RiskHistory identity={text(row.id)} />
    </div>
  );
}

function RiskHistory({ identity }: { identity: string }) {
  const query = useQuery({
    queryKey: [...supplyKey, "risk-history", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/risks/{order_id}/history", {
          params: { path: { order_id: identity } },
          signal,
        }),
      ).then(record),
  });
  const [selected, setSelected] = useState("");
  const detail = useQuery({
    queryKey: [...supplyKey, "risk-evidence", selected],
    enabled: !!selected,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/risks/evidence/{identity}", {
          params: { path: { identity: selected } },
          signal,
        }),
      ).then(record),
  });
  return (
    <details>
      <summary>{p20.copy369}</summary>
      <State query={query} />
      {rows(query.data?.items).map((r) => (
        <p key={text(r.id)}>
          <Button onClick={() => setSelected(text(r.id))}>
            <DateValue value={r.business_date} /> ·{" "}
            {riskStates[text(r.state)] ?? p20.copy351} ·{" "}
            <DateValue value={r.expected_on} />
          </Button>
        </p>
      ))}
      {selected && (
        <>
          <State query={detail} />
          {detail.data && (
            <>
              <p className="muted">{p20.copy370}</p>
              <RiskView data={detail.data} />
            </>
          )}
        </>
      )}
    </details>
  );
}

export function IssueForm({ can, done }: { can: Row; done: () => void }) {
  const [draft, setDraft] = useState<Draft>({
    sku_id: text(rows(can.skus)[0]?.id, ""),
    quantity: "",
    reference: "",
    purpose: "",
  });
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.GET("/v3/supply/procurement/inventory/plan", {
          params: {
            query: { sku_id: draft.sku_id, quantity: Number(draft.quantity) },
          },
        }),
      ).then(record),
  });
  const quantity = Number(draft.quantity);
  if (!rows(can.skus).length)
    return <EmptyState title={p20.copy275} reason={p20.copy371} />;
  return (
    <div className="stack p20-form">
      <Fields
        fields={[
          { key: "sku_id", label: p20.copy024, options: options(can.skus) },
          { key: "quantity", label: p20.copy015, type: "number", min: 1 },
        ]}
        value={draft}
        set={(next) => {
          setDraft(next);
          preview.reset();
        }}
      />
      <Button
        disabled={
          !draft.sku_id ||
          !Number.isSafeInteger(quantity) ||
          quantity < 1 ||
          preview.isPending
        }
        onClick={() => preview.mutate()}
      >
        {p20.copy372}
      </Button>
      <Failure error={preview.error} />
      {preview.data && (
        <>
          <p>
            {p20.copy373}
            <Value value={preview.data.stock} /> {p20.copy374}
            <Value value={preview.data.shortage} /> {p20.copy070}
          </p>
          {rows(preview.data.allocations).map((r, i) => (
            <p key={i}>
              {text(r.lot)} · <Value value={r.quantity} /> {p20.copy020}
              <DateValue value={r.expires_on} />
            </p>
          ))}
          {preview.data.available === true ? (
            <ProcurementForm
              fields={[
                { key: "reference", label: p20.copy375 },
                {
                  key: "purpose",
                  label: p20.copy376,
                  type: "textarea",
                  required: true,
                },
              ]}
              initial={draft}
              submit={(v) =>
                result(
                  api.POST("/v3/supply/procurement/inventory/issues", {
                    body: {
                      sku_id: draft.sku_id,
                      quantity,
                      reference: v.reference,
                      purpose: v.purpose,
                    },
                  }),
                )
              }
              done={done}
              label={p20.copy377}
            />
          ) : (
            <p role="status">{p20.copy378}</p>
          )}
        </>
      )}
    </div>
  );
}
