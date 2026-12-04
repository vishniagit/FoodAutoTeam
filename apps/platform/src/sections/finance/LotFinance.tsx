import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { date } from "../../lib/format";
import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Input, Button, Badge } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, type Data } from "./model";
import { State, NoData, Failure, useWrite, Value } from "./shared";
import { f2 } from "./f2Copy";
import { a } from "./advanced-copy";
import {
  key,
  Note,
  Grid,
  NativeSelect,
  entries,
  today,
  useAttempt,
  writeAllowed,
  stateName,
} from "./advanced-shared";
export default function LotFinance({ me }: { me: Me }) {
  const options = useQuery({
    queryKey: key("lot-options"),
    queryFn: () => response(api.GET("/v3/finance/advanced/lot-costs/options")),
  });
  const costs = useQuery({
    queryKey: key("lot-costs"),
    queryFn: () => response(api.GET("/v3/finance/advanced/lot-costs")),
  });
  const allocations = useQuery({
    queryKey: key("lot-allocations"),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/lot-allocations", {
          params: { query: { limit: 100 } },
        }),
      ),
  });
  const bases = list(options.data),
    rows = list(costs.data);
  const [selected, setSelected] = useState("");
  return (
    <ScreenLayout page="finance:lots" className="p6-lots">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <h2>{a.tabs.lots}</h2>
      <p className="muted">
        {a.lotHint}{" "}
        <a className="f2-cost-link" href="/finance?tab=costs">
          {a.costsLink}
        </a>
      </p>
      <p className="muted">{f2.goodUnits}</p>
      <State query={options} />
      <State query={costs} />
      {options.data && !bases.length && <NoData />}
      {bases.map((b) => {
        const cost = rows.find((r) => r.receipt_id === b.receipt_id);
        return (
          <article className="p21-card stack" key={text(b.receipt_id)}>
            <div className="row-between">
              <Button
                variant="ghost"
                onClick={() =>
                  setSelected(
                    selected === b.receipt_id ? "" : text(b.receipt_id),
                  )
                }
              >
                {text(b.sku_code)} · {text(b.sku_name)} · {text(b.lot)}
              </Button>
              <Badge>{cost ? stateName(cost.status) : a.empty}</Badge>
            </div>
            <p>
              {a.lotCost}: <Value value={cost?.total_cost} /> · {a.unitCost}
                  : <Value value={cost?.unit_cost} />
            </p>
            {cost?.basis_current === false && (
              <div className="row-between">
                <Badge tone="warning">{a.repriceLot}</Badge>
                {writeAllowed(me) && selected !== b.receipt_id && (
                  <Button onClick={() => setSelected(text(b.receipt_id))}>Пересчитать партию</Button>
                )}
              </div>
            )}
            {cost?.status === "finalized" && writeAllowed(me) && (
              <ApplyCost cost={cost} basis={b} />
            )}
            {selected === b.receipt_id && (
              <LotEditor
                key={text(cost?.version, "0")}
                basis={b}
                cost={cost}
                write={writeAllowed(me)}
              />
            )}
          </article>
        );
      })}
      <h3>{a.distribution}</h3>
      {bases.length >= 2 && (
        <Allocation bases={bases} write={writeAllowed(me)} />
      )}
      <h3>{a.allocationSaved}</h3>
      <State query={allocations} />
      {list(record(allocations.data).items).map((r) => (
        <AllocationHistory key={text(r.id)} row={r} />
      ))}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
type Charge = {
  kind: "freight" | "duty" | "tax" | "certification";
  amount: string;
  source_ref: string;
};
export function Charges({
  rows,
  onChange,
}: {
  rows: Charge[];
  onChange: (v: Charge[]) => void;
}) {
  return (
    <div className="stack">
      <h4>{a.charges}</h4>
      {rows.map((r, i) => (
        <div className="p21-row" key={i}>
          <NativeSelect
            label={a.article}
            value={r.kind}
            onChange={(kind) =>
              onChange(
                rows.map((v, n) =>
                  n === i ? { ...v, kind: kind as Charge["kind"] } : v,
                ),
              )
            }
            options={entries(a.chargeKinds)}
          />
          <Input
            label={a.amount}
            required
            value={r.amount}
            onChange={(e) =>
              onChange(
                rows.map((v, n) =>
                  n === i
                    ? { ...v, amount: e.target.value.replace(",", ".") }
                    : v,
                ),
              )
            }
          />
          <Note
            label={a.sourceRef}
            value={r.source_ref}
            onChange={(source_ref) =>
              onChange(rows.map((v, n) => (n === i ? { ...v, source_ref } : v)))
            }
          />
          <Button
            type="button"
            onClick={() => onChange(rows.filter((_, n) => n !== i))}
          >
            {a.remove}
          </Button>
        </div>
      ))}
      <Button
        type="button"
        onClick={() =>
          onChange([...rows, { kind: "freight", amount: "", source_ref: "" }])
        }
      >
        {a.add}
      </Button>
    </div>
  );
}
function LotEditor({
  basis,
  cost,
  write,
}: {
  basis: Data;
  cost?: Data;
  write: boolean;
}) {
  const [source, setSource] = useState(text(cost?.base_cost_source, "")),
    [on, setOn] = useState(text(cost?.effective_on, today())),
    [note, setNote] = useState(text(cost?.note, "")),
    [charges, setCharges] = useState<Charge[]>(
      list(cost?.charges).map((r) => ({
        kind: text(r.kind) as Charge["kind"],
        amount: text(r.amount),
        source_ref: text(r.source_ref),
      })),
    );
  const save = useWrite((finalize: boolean) => {
    const versions = {
      receipt_version: number(basis.receipt_version)!,
      order_version: number(basis.order_version)!,
    };
    const params = { path: { identity: text(cost?.id) } };
    if (finalize)
      return response(
        api.POST("/v3/finance/advanced/lot-costs/{identity}/finalize", {
          params,
          body: { version: number(cost?.version)!, ...versions },
        }),
      );
    const body = {
      receipt_id: text(basis.receipt_id),
      ...versions,
      currency: "RUB" as const,
      effective_on: on,
      base_cost_source: source,
      charges,
      note,
    };
    return cost
      ? response(
          api.PUT("/v3/finance/advanced/lot-costs/{identity}", {
            params,
            body: { ...body, version: number(cost.version)! },
          }),
        )
      : response(api.POST("/v3/finance/advanced/lot-costs", { body }));
  });
  const history = useQuery({
    queryKey: key("lot-history", cost?.id, cost?.version),
    enabled: !!cost?.id,
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/lot-costs/{identity}/history", {
          params: { path: { identity: text(cost?.id) } },
        }),
      ),
  });
  const editable = write && (!cost || cost.status === "draft");
  return (
    <>
      <form
        className="p6-editor"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(false);
        }}
      >
        <FormSection>
          <fieldset disabled={!editable || save.isPending}>
            <Grid>
              <Input label={a.baseSource} required minLength={3} maxLength={1000} placeholder="Счёт № 123 от 01.10.2026" value={source} onChange={(event) => setSource(event.target.value)} />
              <PeriodPicker
                mode="date"
                label={a.effective}
                value={on}
                onChange={setOn}
                required
                max={today()}
              />
              <Input
                label={a.note}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </Grid>
            <Charges rows={charges} onChange={setCharges} />
          </fieldset>
          {editable && (
            <Button type="submit" disabled={save.isPending}>
              {a.save}
            </Button>
          )}
          <Failure error={save.error} />
        </FormSection>
      </form>
      {editable && cost?.basis_current === true && (
        <Button
          disabled={
            save.isPending ||
            source !== cost.base_cost_source ||
            on !== cost.effective_on ||
            note !== cost.note ||
            JSON.stringify(charges) !==
              JSON.stringify(
                list(cost.charges).map((c) => ({
                  kind: c.kind,
                  amount: c.amount,
                  source_ref: c.source_ref,
                })),
              )
          }
          onClick={() => save.mutate(true)}
        >
          {a.finalize}
        </Button>
      )}
      <details>
        <summary>{a.history}</summary>
        <State query={history} />
        {list(history.data).map((h, i) => (
          <p key={i}>
            {a.version} {text(h.version)} ·{" "}
            {stateName(record(h.snapshot).status)} ·{" "}
            <Value value={record(record(h.snapshot).calculation).total_cost} />
          </p>
        ))}
      </details>
    </>
  );
}
function Allocation({ bases, write }: { bases: Data[]; write: boolean }) {
  const [chosen, setChosen] = useState<string[]>([]),
    [source, setSource] = useState(""),
    [note, setNote] = useState(""),
    [on, setOn] = useState(today()),
    [method, setMethod] = useState<
      "quantity" | "purchase_value" | "manual_weight"
    >("quantity"),
    [charges, setCharges] = useState<Charge[]>([]),
    [weights, setWeights] = useState<
      Record<string, { value: string; source: string }>
    >({}),
    [preview, setPreview] = useState<Data | null>(null);
  const attempt = useAttempt();
  const body = {
    receipts: bases
      .filter((b) => chosen.includes(text(b.receipt_id)))
      .map((b) => ({
        receipt_id: text(b.receipt_id),
        receipt_version: number(b.receipt_version)!,
        order_version: number(b.order_version)!,
        ...(method === "manual_weight"
          ? {
              weight_kg: weights[text(b.receipt_id)]?.value,
              weight_source_ref: weights[text(b.receipt_id)]?.source,
            }
          : {}),
      })),
    charges: charges.map((c, i) => ({
      ...c,
      method,
      charge_id: `charge-${i}`,
    })),
    effective_on: on,
    currency: "RUB" as const,
    base_cost_source: source,
    note,
  };
  const fingerprint = JSON.stringify(body);
  const calculate = useMutation({
    mutationFn: () =>
      response(
        api.POST("/v3/finance/advanced/lot-allocations/preview", { body }),
      ),
    onSuccess: (data) => setPreview({ ...record(data), fingerprint }),
  });
  const save = useWrite(
    () =>
      response(
        api.POST("/v3/finance/advanced/lot-allocations", {
          body: {
            ...body,
            preview_hash: text(preview?.preview_hash),
            idempotency_key: attempt(body),
          },
        }),
      ),
    () => setPreview(null),
  );
  return (
    <form
      className="p21-card stack"
      onSubmit={(e) => {
        e.preventDefault();
        calculate.mutate();
      }}
    >
      <FormSection>
        <fieldset disabled={calculate.isPending || save.isPending}>
          <Grid>
            {bases.map((b) => (
              <div key={text(b.receipt_id)}>
                <label className="p6-check">
                  <input
                    type="checkbox"
                    checked={chosen.includes(text(b.receipt_id))}
                    onChange={(e) =>
                      setChosen(
                        e.target.checked
                          ? [...chosen, text(b.receipt_id)]
                          : chosen.filter((id) => id !== b.receipt_id),
                      )
                    }
                  />
                  {text(b.sku_code)} · {text(b.lot)}
                </label>
                {method === "manual_weight" &&
                  chosen.includes(text(b.receipt_id)) && (
                    <>
                      <Input
                        label={a.weight}
                        value={weights[text(b.receipt_id)]?.value || ""}
                        required
                        onChange={(e) =>
                          setWeights({
                            ...weights,
                            [text(b.receipt_id)]: {
                              ...weights[text(b.receipt_id)],
                              value: e.target.value.replace(",", "."),
                            },
                          })
                        }
                      />
                      <Input
                        label={a.weightSource}
                        value={weights[text(b.receipt_id)]?.source || ""}
                        required
                        minLength={3}
                        onChange={(e) =>
                          setWeights({
                            ...weights,
                            [text(b.receipt_id)]: {
                              ...weights[text(b.receipt_id)],
                              source: e.target.value,
                            },
                          })
                        }
                      />
                    </>
                  )}
              </div>
            ))}
          </Grid>
          <Grid>
            <NativeSelect
              label={a.method}
              value={method}
              onChange={(v) => setMethod(v as typeof method)}
              options={entries(a.methods)}
            />
            <PeriodPicker
              mode="date"
              label={a.effective}
              value={on}
              onChange={setOn}
              max={today()}
              required
            />
            <Input label={a.baseSource} required minLength={3} maxLength={1000} placeholder="Счёт № 123 от 01.10.2026" value={source} onChange={(event) => setSource(event.target.value)} />
            <Input
              label={a.note}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </Grid>
          <Charges rows={charges} onChange={setCharges} />
        </fieldset>
        <Button
          type="submit"
          disabled={chosen.length < 2 || !charges.length || calculate.isPending}
        >
          {a.preview}
        </Button>
        <Failure error={calculate.error} />
        <Failure error={save.error} />
        {preview && preview.fingerprint === fingerprint && (
          <>
            <AllocationResult result={record(preview.result)} />
            {write && (
              <Button
                type="button"
                disabled={save.isPending}
                onClick={() => save.mutate()}
              >
                {a.save}
              </Button>
            )}
          </>
        )}
      </FormSection>
    </form>
  );
}
function AllocationResult({ result }: { result: Data }) {
  return (
    <>
      <p>
        {a.total}: <Value value={record(result.totals).total_cost} />
      </p>
      {list(result.lots).map((l, i) => (
        <p key={i}>
          {text(l.sku_code, text(l.receipt_id))} · {text(l.lot)} ·{" "}
          <Value value={l.total_cost} /> · {a.unitCost}:{" "}
          <Value value={record(l.unit_calculation).unit_cost_rounded} />
        </p>
      ))}
    </>
  );
}
function AllocationHistory({ row }: { row: Data }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: key("allocation", row.id),
    enabled: open,
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/lot-allocations/{identity}", {
          params: { path: { identity: text(row.id) } },
        }),
      ),
  });
  return (
    <details
      className="p21-card"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        {date(text(row.effective_on))} ·{" "}
        <Value value={record(row.totals).total_cost} />
      </summary>
      <State query={query} />
      {query.data && (
        <AllocationResult result={record(record(query.data).result)} />
      )}
    </details>
  );
}

function ApplyCost({ cost, basis }: { cost: Data; basis: Data }) {
  const history = useQuery({
    queryKey: key("cost-history", basis.sku_id),
    queryFn: () =>
      response(
        api.GET("/v3/costs/{identity}/history", {
          params: { path: { identity: text(basis.sku_id) } },
        }),
      ),
  });
  const [requestKey] = useState(() => crypto.randomUUID());
  const save = useWrite(() =>
    response(
      api.POST("/v3/finance/advanced/lot-costs/{identity}/apply", {
        params: { path: { identity: text(cost.id) } },
        body: {
          version: Number(cost.version),
          expected_version: Math.max(
            0,
            ...list(history.data?.items).map((r) => Number(r.version)),
          ),
          request_key: requestKey,
        },
      }),
    ),
  );
  return (
    <div>
      <Button
        disabled={
          !history.data ||
          !cost.basis_current ||
          save.isPending ||
          save.isSuccess
        }
        onClick={() => save.mutate()}
      >
        {f2.applyCost}
      </Button>
      <Failure error={save.error || history.error} />
    </div>
  );
}
