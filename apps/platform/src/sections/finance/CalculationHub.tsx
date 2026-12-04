import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { date } from "../../lib/format";
import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Input, Button, Toolbar } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, type Data } from "./model";
import { State, NoData, Value, Failure, useWrite } from "./shared";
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
  Results,
  Pager,
} from "./advanced-shared";
import {
  scenarioFields,
  parseScenario,
  previewMatches,
  type ScenarioKind,
} from "./advanced-model";
export default function CalculationHub({ me }: { me: Me }) {
  const [kind, setKind] = useState<ScenarioKind | "sources" | "cashBudget">(
      "economics",
    ),
    [sku, setSku] = useState(""),
    [on, setOn] = useState(today());
  const query = useQuery({
    queryKey: key("calc-overview", on),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/calculations", {
          params: { query: { as_of: on } },
        }),
      ),
  });
  const products = list(record(query.data).items);
  return (
    <ScreenLayout page="finance:calculations">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <h2>{a.tabs.calculations}</h2>
      <Toolbar>
        <NativeSelect
          label={a.tabs.calculations}
          value={kind}
          onChange={(v) => setKind(v as typeof kind)}
          options={entries(a.calcKinds)}
        />
        <PeriodPicker mode="date" label={a.asOf} value={on} onChange={setOn} />
        {kind !== "cashBudget" && (
          <NativeSelect
            label={a.sku}
            value={sku}
            onChange={setSku}
            options={[
              { value: "", label: a.choose },
              ...products.map((p) => ({
                value: text(p.id),
                label: `${text(p.code)} · ${text(p.name)}`,
              })),
            ]}
          />
        )}
      </Toolbar>
      <State query={query} />
      {kind === "sources" ? (
        <CalculationSources products={products} write={writeAllowed(me)} />
      ) : kind === "cashBudget" ? (
        <CashBudget write={writeAllowed(me)} on={on} />
      ) : sku ? (
        <Scenario
          key={kind + ":" + sku + ":" + on}
          kind={kind}
          sku={sku}
          on={on}
          write={writeAllowed(me)}
        />
      ) : (
        <NoData reason={a.choose} />
      )}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
function Scenario({
  kind,
  sku,
  on,
  write,
}: {
  kind: ScenarioKind;
  sku: string;
  on: string;
  write: boolean;
}) {
  const [values, setValues] = useState<Record<string, string>>({}),
    [source, setSource] = useState(""),
    [provider, setProvider] = useState("wb"),
    [basis, setBasis] = useState("manual_channel_allocation"),
    [preview, setPreview] = useState<Data | null>(null),
    [invalid, setInvalid] = useState(false);
  const [inbound, setInbound] = useState<
      { day: string; quantity: string; source_ref: string }[]
    >([]),
    [scores, setScores] = useState<
      {
        criterion: string;
        evaluator: string;
        score: string;
        scale: 5 | 10;
        category: "sensory" | "repurchase";
      }[]
    >([]);
  const attempt = useAttempt();
  const parsed = parseScenario(kind, values),
    inputs = {
      ...parsed,
      as_of: on,
      source_ref: source,
      ...(kind === "economics"
        ? { channel: provider }
        : kind === "procurement"
          ? {
              channel: provider,
              stock_basis: basis,
              inbound: inbound.map((r) => ({
                ...r,
                quantity: Number(r.quantity),
              })),
            }
          : { scores }),
    };
  const body = { kind, inputs };
  const calculate = useMutation({
    mutationFn: () =>
      response(
        api.POST(
          "/v3/finance/advanced/calculations/products/{sku_id}/preview",
          { params: { path: { sku_id: sku } }, body },
        ),
      ),
    onSuccess: (data) =>
      setPreview({ ...record(data), fingerprint: JSON.stringify(body) }),
  });
  const save = useWrite(() =>
    response(
      api.POST("/v3/finance/advanced/calculations/products/{sku_id}/records", {
        params: { path: { sku_id: sku } },
        body: {
          kind,
          inputs,
          preview_hash: text(preview?.preview_hash),
          request_key: attempt(body),
        },
      }),
    ),
  );
  const history = useQuery({
    queryKey: key("calc-records", sku),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/calculations/products/{sku_id}/records", {
          params: { path: { sku_id: sku } },
        }),
      ),
  });
  const costs = useQuery({
    queryKey: key("calc-costs", sku),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/calculations/products/{sku_id}/costs", {
          params: { path: { sku_id: sku } },
        }),
      ),
  });
  return (
    <>
      <p className="muted">
        {a.costHint} <a href="/finance?tab=costs">{a.costsLink}</a>
      </p>
      <State query={costs} />
      <form
        className="p21-card stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (!parsed) {
            setInvalid(true);
            return;
          }
          setInvalid(false);
          calculate.mutate();
        }}
      >
        <FormSection>
          <fieldset disabled={calculate.isPending || save.isPending}>
            <Grid>
              {kind !== "launch" && (
                <NativeSelect
                  label={a.provider}
                  value={provider}
                  onChange={(v) => {
                    setProvider(v);
                    if (v !== "all") setBasis("manual_channel_allocation");
                  }}
                  options={[
                    { value: "wb", label: "WB" },
                    { value: "ozon", label: "Ozon" },
                    ...(kind === "procurement"
                      ? [{ value: "all", label: a.all }]
                      : []),
                  ]}
                />
              )}
              {kind === "procurement" && (
                <NativeSelect
                  label={a.source}
                  value={basis}
                  onChange={setBasis}
                  options={[
                    { value: "manual_channel_allocation", label: a.provider },
                    ...(provider === "all"
                      ? [{ value: "global_shared_stock", label: a.all }]
                      : []),
                  ]}
                />
              )}{" "}
              {scenarioFields[kind].map((name) => (
                <Input
                  key={name}
                  label={a.fields[name as keyof typeof a.fields]}
                  placeholder={name.endsWith("_pct") || name.endsWith("_percent") ? "Например, 25" : "Например, 1 500"}
                  value={values[name] || ""}
                  onChange={(e) =>
                    setValues({ ...values, [name]: e.target.value })
                  }
                  required
                  inputMode="decimal"
                />
              ))}
              <Note label={a.calcSource} value={source} onChange={setSource} />
            </Grid>
            {kind === "procurement" && (
              <>
                <h3>{a.schedule}</h3>
                {inbound.map((r, i) => (
                  <Grid key={i}>
                    <PeriodPicker
                      mode="date"
                      label={a.due}
                      value={r.day}
                      onChange={(day) =>
                        setInbound(
                          inbound.map((v, n) => (n === i ? { ...v, day } : v)),
                        )
                      }
                      required
                      min={on}
                    />
                    <Input
                      label={a.headings.quantity}
                      value={r.quantity}
                      required
                      inputMode="numeric"
                      onChange={(e) =>
                        setInbound(
                          inbound.map((v, n) =>
                            n === i ? { ...v, quantity: e.target.value } : v,
                          ),
                        )
                      }
                    />
                    <Note
                      value={r.source_ref}
                      onChange={(source_ref) =>
                        setInbound(
                          inbound.map((v, n) =>
                            n === i ? { ...v, source_ref } : v,
                          ),
                        )
                      }
                    />
                    <Button
                      type="button"
                      onClick={() =>
                        setInbound(inbound.filter((_, n) => n !== i))
                      }
                    >
                      {a.remove}
                    </Button>
                  </Grid>
                ))}
                <Button
                  type="button"
                  onClick={() =>
                    setInbound([
                      ...inbound,
                      { day: on, quantity: "", source_ref: "" },
                    ])
                  }
                >
                  {a.add}
                </Button>
              </>
            )}
            {kind === "launch" && (
              <>
                <h3>{a.tasting}</h3>
                {scores.map((r, i) => (
                  <Grid key={i}>
                    <Input
                      label={a.criterion}
                      required
                      value={r.criterion}
                      onChange={(e) =>
                        setScores(
                          scores.map((v, n) =>
                            n === i ? { ...v, criterion: e.target.value } : v,
                          ),
                        )
                      }
                    />
                    <Input
                      label={a.evaluator}
                      required
                      value={r.evaluator}
                      onChange={(e) =>
                        setScores(
                          scores.map((v, n) =>
                            n === i ? { ...v, evaluator: e.target.value } : v,
                          ),
                        )
                      }
                    />
                    <Input
                      label={a.score}
                      required
                      value={r.score}
                      onChange={(e) =>
                        setScores(
                          scores.map((v, n) =>
                            n === i
                              ? {
                                  ...v,
                                  score: e.target.value.replace(",", "."),
                                }
                              : v,
                          ),
                        )
                      }
                    />
                    <NativeSelect
                      label={a.scale}
                      value={String(r.scale)}
                      onChange={(v) =>
                        setScores(
                          scores.map((s, n) =>
                            n === i ? { ...s, scale: Number(v) as 5 | 10 } : s,
                          ),
                        )
                      }
                      options={[
                        { value: "5", label: "5" },
                        { value: "10", label: "10" },
                      ]}
                    />
                    <NativeSelect
                      label={a.category}
                      value={r.category}
                      onChange={(category) =>
                        setScores(
                          scores.map((s, n) =>
                            n === i
                              ? {
                                  ...s,
                                  category: category as typeof s.category,
                                }
                              : s,
                          ),
                        )
                      }
                      options={[
                        { value: "sensory", label: a.taste },
                        { value: "repurchase", label: a.repurchase },
                      ]}
                    />
                    <Button
                      type="button"
                      onClick={() =>
                        setScores(scores.filter((_, n) => n !== i))
                      }
                    >
                      {a.remove}
                    </Button>
                  </Grid>
                ))}
                <Button
                  type="button"
                  onClick={() =>
                    setScores([
                      ...scores,
                      {
                        criterion: "",
                        evaluator: "",
                        score: "",
                        scale: 5,
                        category: "sensory",
                      },
                    ])
                  }
                >
                  {a.add}
                </Button>
              </>
            )}
          </fieldset>
          <Button type="submit" disabled={calculate.isPending}>
            {a.preview}
          </Button>
          {invalid && <p role="alert">{a.inputInvalid}</p>}
          <Failure error={calculate.error} />
          <Failure error={save.error} />
          {preview && previewMatches(preview, body) && (
            <>
              <Results data={preview} />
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
      <h3>{a.saved}</h3>
      <State query={history} />
      {list(record(history.data).items)
        .filter((r) => r.kind === kind)
        .map((r) => (
          <details className="p21-card" key={text(r.id)}>
            <summary>
              {r.created_at ? date(text(r.created_at)) : a.unknown} ·{" "}
              {a.calcKinds[kind]}
            </summary>
            <Results data={record(r.snapshot)} />
          </details>
        ))}
    </>
  );
}
function CalculationSources({
  products,
  write,
}: {
  products: Data[];
  write: boolean;
}) {
  const [offset, setOffset] = useState(0),
    [q, setQ] = useState(""),
    [kind, setKind] = useState(""),
    [unmatched, setUnmatched] = useState(false);
  const rows = useQuery({
    queryKey: key("calc-rows", offset, q, kind, unmatched),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/calculations/rows", {
          params: {
            query: { offset, limit: 25, q, kind: kind || undefined, unmatched },
          },
        }),
      ),
  });
  return (
    <>
      <Toolbar>
        <Input
          label={a.search}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
          }}
        />
        <NativeSelect
          label={a.category}
          value={kind}
          onChange={(v) => {
            setKind(v);
            setOffset(0);
          }}
          options={[{ value: "", label: a.all }, ...entries(a.sourceKinds)]}
        />
        <label className="p6-check">
          <input
            type="checkbox"
            checked={unmatched}
            onChange={(e) => {
              setUnmatched(e.target.checked);
              setOffset(0);
            }}
          />
          {a.unmatchedOnly}
        </label>
      </Toolbar>
      {write && <ImportSource />}
      <State query={rows} />
      {list(record(rows.data).items).map((r) => (
        <SourceRow
          key={text(r.id) + ":" + text(r.version)}
          row={r}
          products={products}
          write={write}
        />
      ))}
      {rows.data && !list(record(rows.data).items).length && <NoData />}
      <Pager
        offset={offset}
        more={offset + 25 < (number(record(rows.data).total) ?? 0)}
        onChange={setOffset}
      />
    </>
  );
}
function ImportSource() {
  const [parsed, setParsed] = useState<Data | null>(null),
    [source, setSource] = useState(""),
    [preview, setPreview] = useState<Data | null>(null);
  const body = {
    name: text(parsed?.name),
    source_ref: source,
    metadata: record(parsed?.metadata),
    rows: list(parsed?.rows),
  };
  const read = useMutation({
    mutationFn: (file: File) =>
      response(
        api.POST("/v3/finance/advanced/calculations/read-file", {
          params: { query: { filename: file.name } },
          body: file as unknown as string,
          bodySerializer: () => file,
        }),
      ),
    onSuccess: (d) => {
      setParsed(record(d));
      setPreview(null);
    },
  });
  const check = useMutation({
    mutationFn: () =>
      response(
        api.POST("/v3/finance/advanced/calculations/imports/preview", { body }),
      ),
    onSuccess: (d) =>
      setPreview({ ...record(d), fingerprint: JSON.stringify(body) }),
  });
  const save = useWrite(
    () =>
      response(api.POST("/v3/finance/advanced/calculations/imports", { body })),
    () => {
      setParsed(null);
      setPreview(null);
    },
  );
  return (
    <details className="p21-card">
      <summary>{a.import}</summary>
      <div className="p6-editor">
        <Input
          label={a.file}
          type="file"
          accept=".xlsx,.csv"
          disabled={read.isPending}
          onChange={(e) => {
            setParsed(null);
            setPreview(null);
            read.reset();
            if (e.target.files?.[0]) read.mutate(e.target.files[0]);
          }}
        />
        <Note label={a.source} value={source} onChange={setSource} />
        <Button
          disabled={
            !parsed || source.length < 3 || check.isPending || read.isPending
          }
          onClick={() => check.mutate()}
        >
          {a.importPreview}
        </Button>
        {preview && previewMatches(preview, body) && (
          <>
            <p>
              {a.row}: {text(preview.total)} · {a.current}:{" "}
              {text(preview.matched)}
            </p>
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              {a.importSave}
            </Button>
          </>
        )}
        <Failure error={read.error} />
        <Failure error={check.error} />
        <Failure error={save.error} />
      </div>
    </details>
  );
}
function SourceRow({
  row,
  products,
  write,
}: {
  row: Data;
  products: Data[];
  write: boolean;
}) {
  const [sku, setSku] = useState(text(row.sku_id, "")),
    [note, setNote] = useState("");
  const payload = record(row.payload);
  const comparison = useQuery({
    queryKey: key("source-comparison", row.id, sku),
    enabled: !!sku,
    queryFn: () =>
      response(
        api.GET(
          "/v3/finance/advanced/calculations/rows/{identity}/comparison",
          {
            params: {
              path: { identity: text(row.id) },
              query: { sku_id: sku },
            },
          },
        ),
      ),
  });
  const resolve = useWrite((action: "link" | "reject") =>
    response(
      api.POST("/v3/finance/advanced/calculations/rows/{identity}/resolve", {
        params: { path: { identity: text(row.id) } },
        body: {
          version: number(row.version)!,
          action,
          sku_id: sku || null,
          note,
        },
      }),
    ),
  );
  return (
    <details className="p21-card">
      <summary>
        {text(payload.code)} · {text(payload.name)} · {text(row.sheet)} ·{" "}
        {text(row.source_line)}
      </summary>
      <p>
        {text(row.status)} · <Value value={payload.cost} />
      </p>
      {Array.isArray(row.issues) &&
        row.issues.map((issue, i) => <p key={i}>{text(issue)}</p>)}
      {write && !["applied", "development"].includes(text(row.status)) && (
        <>
          <NativeSelect
            label={a.sku}
            value={sku}
            onChange={setSku}
            options={[
              { value: "", label: a.choose },
              ...products.map((p) => ({
                value: text(p.id),
                label: `${text(p.code)} · ${text(p.name)}`,
              })),
            ]}
          />
          <Note value={note} onChange={setNote} />
          <State query={comparison} />
          {comparison.data && (
            <Grid>
              {["source", "catalog"].map((k) => (
                <p key={k}>
                  {k === "source" ? a.source : a.sku}:{" "}
                  {text(record(record(comparison.data)[k]).code)} ·{" "}
                  {text(record(record(comparison.data)[k]).name)} ·{" "}
                  {text(record(record(comparison.data)[k]).weight, "")}
                </p>
              ))}
            </Grid>
          )}
          <div className="toolbar">
            <Button
              disabled={
                !sku || !comparison.data || note.length < 3 || resolve.isPending
              }
              onClick={() => resolve.mutate("link")}
            >
              {a.resolve}
            </Button>
            <Button
              disabled={note.length < 3 || resolve.isPending}
              onClick={() => resolve.mutate("reject")}
            >
              {a.rejectRow}
            </Button>
          </div>
          <Failure error={resolve.error} />
        </>
      )}
    </details>
  );
}
function CashBudget({ write, on }: { write: boolean; on: string }) {
  const [since, setSince] = useState(on),
    [until, setUntil] = useState(on),
    [opening, setOpening] = useState(""),
    [source, setSource] = useState(""),
    [lines, setLines] = useState<
      {
        day: string;
        direction: "in" | "out";
        category:
          "sales" | "procurement" | "opex" | "financing" | "tax" | "other";
        amount: string;
        source_ref: string;
        external_ref: string;
      }[]
    >([]),
    [preview, setPreview] = useState<Data | null>(null);
  const attempt = useAttempt();
  const inputs = {
    since,
    until,
    opening_cash: opening,
    source_ref: source,
    lines,
  };
  const calculate = useMutation({
    mutationFn: () =>
      response(
        api.POST("/v3/finance/advanced/calculations/budget/preview", {
          body: inputs,
        }),
      ),
    onSuccess: (d) =>
      setPreview({ ...record(d), fingerprint: JSON.stringify(inputs) }),
  });
  const save = useWrite(() =>
    response(
      api.POST("/v3/finance/advanced/calculations/budget/records", {
        body: {
          inputs,
          preview_hash: text(preview?.preview_hash),
          request_key: attempt(inputs),
        },
      }),
    ),
  );
  const history = useQuery({
    queryKey: key("cash-budget-records"),
    queryFn: () =>
      response(api.GET("/v3/finance/advanced/calculations/budget/records")),
  });
  return (
    <>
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
              <PeriodPicker
                label={a.headings.since}
                mode="date"
                value={since}
                onChange={setSince}
                required
              />
              <PeriodPicker
                label={a.headings.until}
                mode="date"
                value={until}
                onChange={setUntil}
                required
                min={since}
              />
              <Input
                label={a.opening}
                value={opening}
                onChange={(e) => setOpening(e.target.value.replace(",", "."))}
                required
              />
              <Note label={a.source} value={source} onChange={setSource} />
            </Grid>
            {lines.map((r, i) => (
              <div className="p21-card" key={i}>
                <Grid>
                  <PeriodPicker
                    mode="date"
                    label={a.due}
                    value={r.day}
                    onChange={(day) =>
                      setLines(
                        lines.map((v, n) => (n === i ? { ...v, day } : v)),
                      )
                    }
                    required
                  />
                  <NativeSelect
                    label={a.direction}
                    value={r.direction}
                    onChange={(direction) =>
                      setLines(
                        lines.map((v, n) =>
                          n === i
                            ? {
                                ...v,
                                direction: direction as typeof v.direction,
                              }
                            : v,
                        ),
                      )
                    }
                    options={[
                      { value: "in", label: a.cashIn },
                      { value: "out", label: a.cashOut },
                    ]}
                  />
                  <NativeSelect
                    label={a.article}
                    value={r.category}
                    onChange={(category) =>
                      setLines(
                        lines.map((v, n) =>
                          n === i
                            ? { ...v, category: category as typeof v.category }
                            : v,
                        ),
                      )
                    }
                    options={entries(a.cashCategories)}
                  />
                  <Input
                    label={a.amount}
                    required
                    value={r.amount}
                    onChange={(e) =>
                      setLines(
                        lines.map((v, n) =>
                          n === i
                            ? { ...v, amount: e.target.value.replace(",", ".") }
                            : v,
                        ),
                      )
                    }
                  />
                  <Note
                    label={a.source}
                    value={r.source_ref}
                    onChange={(source_ref) =>
                      setLines(
                        lines.map((v, n) =>
                          n === i ? { ...v, source_ref } : v,
                        ),
                      )
                    }
                  />
                </Grid>
                <Button
                  type="button"
                  onClick={() => setLines(lines.filter((_, n) => n !== i))}
                >
                  {a.remove}
                </Button>
              </div>
            ))}
            <Button
              type="button"
              onClick={() =>
                setLines([
                  ...lines,
                  {
                    day: since,
                    direction: "out",
                    category: "opex",
                    amount: "",
                    source_ref: "",
                    external_ref: crypto.randomUUID(),
                  },
                ])
              }
            >
              {a.add}
            </Button>
          </fieldset>
          <Button type="submit" disabled={!lines.length || calculate.isPending}>
            {a.preview}
          </Button>
          <Failure error={calculate.error} />
          <Failure error={save.error} />
          {preview && previewMatches(preview, inputs) && (
            <>
              <Results data={preview} />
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
      <h3>{a.saved}</h3>
      <State query={history} />
      {list(record(history.data).items).map((r) => (
        <details key={text(r.id)} className="p21-card">
          <summary>
            {r.created_at ? date(text(r.created_at)) : a.unknown}
          </summary>
          <Results data={record(r.snapshot)} />
        </details>
      ))}
    </>
  );
}
