import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { paths } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Select,
  Toolbar,
  Badge,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import {
  Failure,
  State,
  Table,
  Value,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { supplyKey } from "./queries";
import { actorLabel, ff as t } from "./fulfillment-copy";
import "./fulfillment.css";
import UnitArticles from "./UnitArticles";
import { f } from "../finance/copy";
import { financeDictionary } from "../finance/shared";
import { unitSync } from "../finance/unit-sync-copy";

type Change =
  paths["/v3/supply/fulfillment/review"]["post"]["requestBody"]["content"]["application/json"]["items"][number];
type Proposal = NonNullable<Change["proposal"]>;
const statuses = Object.entries(t.statuses).map(([value, label]) => ({
  value,
  label,
}));
const confidences = Object.entries(t.confidences).map(([value, label]) => ({
  value,
  label,
}));
const statusLabel = (v: unknown) =>
  t.statuses[text(v) as keyof typeof t.statuses] ?? text(v);

export function composition(value: unknown, products: Row[], kind = "article") {
  const p = record(value);
  const name = (id: unknown) => {
    const sku = products.find((s) => s.id === id);
    return sku ? `${text(sku.code)} · ${text(sku.name)}` : text(id);
  };
  return rows(p.components).length
    ? rows(p.components)
        .map((c) => `${name(c.sku_id)} × ${text(c.quantity)}`)
        .join("; ")
    : p.sku_id && kind !== "kit"
      ? `${name(p.sku_id)} × ${text(p.factor, "1")}`
      : t.noParts;
}

export default function Fulfillment({ me }: { me: Me }) {
  const client = useQueryClient();
  const canReadProcurement = me.permissions.includes("procurement.read");
  const canReadFinance = me.permissions.includes("finance.read");
  const finance = useQuery({ ...financeDictionary, enabled: canReadFinance });
  const canReadUnit = canReadFinance && finance.data?.payroll_access === true;
  const query = useQuery({
    queryKey: [...supplyKey, "fulfillment"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/fulfillment", { signal })),
    enabled: canReadProcurement,
  });
  const [selectedKind, setKind] = useState(canReadProcurement ? "article" : "unit"),
    // Confirmed decisions are hidden by default: the screen opens on what still needs a decision.
    [status, setStatus] = useState("pending"),
    [confidence, setConfidence] = useState(""),
    [search, setSearch] = useState("");
  const kind = !canReadProcurement ? "unit" : selectedKind === "unit" && !canReadUnit ? "article" : selectedKind;
  const [selected, setSelected] = useState<Record<string, number>>({}),
    [editing, setEditing] = useState<Row | null>(null),
    [history, setHistory] = useState<Row | null>(null);
  const products = rows(query.data?.products);
  const shown = rows(query.data?.items).filter(
    (r) =>
      r.kind === kind &&
      (!status || r.status === status) &&
      (!confidence || r.confidence === confidence) &&
      `${text(r.code)} ${text(r.name)}`
        .toLocaleLowerCase("ru")
        .includes(search.toLocaleLowerCase("ru")),
  );
  const canWrite = me.permissions.includes("procurement.write");
  const save = useMutation({
    mutationFn: (items: Change[]) =>
      result(api.POST("/v3/supply/fulfillment/review", { body: { items } })),
    onSuccess: async () => {
      setSelected({});
      setEditing(null);
      await Promise.all([
        client.invalidateQueries({ queryKey: supplyKey }),
        client.invalidateQueries({ queryKey: ["platform", "products"] }),
        client.invalidateQueries({ queryKey: ["platform", "onec"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  const act = (row: Row, action: Change["action"]): Change => ({
    id: text(row.id),
    version: Number(row.version),
    action,
  });
  const chooseFilter = (change: (v: string) => void, value: string) => {
    change(value);
    setSelected({});
  };
  return (
    <ScreenLayout
      page="supply:fulfillment"
      className="stack dashboard-gap ff-registry"
    >
      <ScreenBlock id="details" title={blockTitle(t.title, layoutCopy.details)}>
        <Card title={t.title}>
        <p className="muted">{t.warning}</p>
        {(canReadProcurement || canReadUnit) && <Tabs
          label={t.title}
          value={kind}
          onChange={(v) => chooseFilter(setKind, v)}
          items={[
            ...(canReadProcurement ? [
              { value: "article", label: t.articles },
              { value: "kit", label: t.kits },
            ] : []),
            ...(canReadUnit
              ? [{ value: "unit", label: unitSync.articles }]
              : []),
          ]}
        />}
        {kind === "unit" && canReadUnit ? (
          <UnitArticles me={me} />
        ) : !canReadProcurement ? (
          canReadFinance && (finance.isPending || finance.isError) ? <State query={finance} />
            : <EmptyState title={f.denied} reason={f.payrollHint} />
        ) : (
          <>
            <Toolbar>
              <Input
                label={t.search}
                value={search}
                onChange={(e) => chooseFilter(setSearch, e.target.value)}
              />
              <Select
                label={t.status}
                value={status || "all"}
                onChange={(v) => chooseFilter(setStatus, v === "all" ? "" : v)
                  }
                  options={[
                    { value: "all", label: t.allStatuses },
                    ...statuses,
                  ]}
                />
              <Select
                label={t.confidence}
                value={confidence || "all"}
                onChange={(v) =>
                  chooseFilter(setConfidence, v === "all" ? "" : v)
                }
                options={[
                  { value: "all", label: t.allConfidences },
                  ...confidences,
                ]}
              />
              {canWrite && (
                <Button
                  disabled={!Object.keys(selected).length || save.isPending}
                  onClick={() =>
                    save.mutate(
                      shown
                        .filter((r) => text(r.id) in selected)
                        .map((r) => ({
                          ...act(r, "confirm"),
                          version: selected[text(r.id)],
                        })),
                    )
                  }
                >
                  {t.selected} ({Object.keys(selected).length})
                </Button>
              )}
            </Toolbar>
            <State query={query} />
            <Failure error={save.error} />
            {save.isSuccess && <p role="status">{t.done}</p>}
            {!query.isPending && !shown.length && (
              <p>{status === "pending" && !search && !confidence ? t.allDone : t.empty}</p>
            )}
            <div className="ff-list">
              {shown.map((row) => (
                <article
                  className="ff-decision"
                  key={text(row.id)}
                  data-ff-code={text(row.code)}
                >
                  <div className="row-between p12-wrap">
                    <h3>
                      {text(row.name)}{" "}
                      <small className="muted">{text(row.code)}</small>
                    </h3>
                    {canWrite && (
                      <Checkbox
                        label={`${t.select}: ${text(row.code)}`}
                        checked={text(row.id) in selected}
                        onChange={(checked) =>
                          setSelected((old) =>
                            checked
                              ? { ...old, [text(row.id)]: Number(row.version),
                                  }
                              : Object.fromEntries(
                                  Object.entries(old).filter(
                                    ([id]) => id !== row.id,
                                  ),
                                ),
                          )
                        }
                      />
                    )}
                  </div>
                  <div className="row p12-wrap">
                    <Badge
                      tone={row.status === "pending" ? "warning" : "neutral"}
                    >
                      {statusLabel(row.status)}
                    </Badge>
                    <span>
                      {t.confidence}:{" "}
                      {
                        t.confidences[
                          text(row.confidence) as keyof typeof t.confidences
                        ]
                      }
                    </span>
                  </div>
                  <p>{composition(row.proposal, products, text(row.kind))}</p>
                  <p className="muted">
                    {t.explanation}: {text(row.explanation)}
                  </p>
                  <dl className="ff-stock">
                    {(kind === "article"
                      ? [[t.quantity, row.quantity]]
                      : [
                          [t.ready, row.ready],
                          [t.assembly, row.can_assemble],
                          [t.available, row.available],
                        ]
                    ).map(([label, value]) => (
                      <div key={text(label)}>
                        <dt>{text(label)}</dt>
                        <dd>
                          <Value value={value} reason={t.missing} />
                        </dd>
                      </div>
                    ))}
                  </dl>
                  <div className="row p12-wrap">
                    {canWrite && (
                      <>
                        <Button
                          disabled={save.isPending}
                          onClick={() => save.mutate([act(row, "confirm")])}
                        >
                          {t.confirm}
                        </Button>
                        <Button
                          disabled={save.isPending}
                          onClick={() => setEditing(row)}
                        >
                          {t.edit}
                        </Button>
                        <Button
                          disabled={save.isPending}
                          onClick={() => save.mutate([act(row, "reject")])}
                        >
                          {t.reject}
                        </Button>
                      </>
                    )}
                    <Button variant="ghost" onClick={() => setHistory(row)}>
                      {t.history}
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          </>
        )}
      </Card>
      </ScreenBlock>
      <Dialog
        open={!!editing}
        onOpenChange={(open) => {
          if (!open) setEditing(null);
        }}
        title={t.edit}
        description={text(editing?.name)}
      >
        {editing && (
          <Editor
            key={text(editing.id)}
            row={editing}
            products={products}
            canCreate={me.permissions.includes("catalog.write")}
            pending={save.isPending}
            error={save.error}
            save={(proposal) =>
              save.mutate([{ ...act(editing, "confirm"), proposal }])
            }
          />
        )}
      </Dialog>
      <Dialog
        open={!!history}
        onOpenChange={(open) => {
          if (!open) setHistory(null);
        }}
        title={t.history}
        description={text(history?.name)}
      >
        {history && <History row={history} products={products} />}
      </Dialog>
    </ScreenLayout>
  );
}

function Editor({
  row,
  products,
  canCreate,
  pending,
  error,
  save,
}: {
  row: Row;
  products: Row[];
  canCreate: boolean;
  pending: boolean;
  error: unknown;
  save: (proposal: Proposal) => void;
}) {
  const original = record(row.proposal);
  const [sku, setSku] = useState(text(original.sku_id, "")),
    [factor, setFactor] = useState(text(original.factor, "1"));
  const [parts, setParts] = useState(
    rows(original.components).map((c) => ({
      sku_id: text(c.sku_id),
      quantity: Number(c.quantity),
    })),
  );
  const [create, setCreate] = useState(false),
    [code, setCode] = useState(text(row.code)),
    [name, setName] = useState(text(row.name)),
    [isComponent, setComponent] = useState(true);
  const options = [
    { value: "none", label: t.choose },
    ...products.map((p) => ({
      value: text(p.id),
      label: `${text(p.code)} · ${text(p.name)}`,
    })),
  ];
  const valid =
    row.kind === "kit"
      ? parts.length > 0 &&
        parts.every(
          (c) => c.sku_id && Number.isInteger(c.quantity) && c.quantity > 0,
        ) &&
        new Set(parts.map((c) => c.sku_id)).size === parts.length
      : (create ? !!code.trim() && !!name.trim() : !!sku) && Number(factor) > 0;
  return (
    <form
      className="stack dashboard-gap"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid)
          save({
            sku_id: create ? null : sku,
            factor,
            components: parts,
            new_is_component: isComponent,
            ...(create
              ? {
                  new_code: code.trim(),
                  new_name: name.trim(),
                }
              : {}),
          });
      }}
    >
      <FormSection>
        {row.kind === "article" ? (
          <>
            {canCreate && (
              <label className="row">
                <Checkbox
                  label={t.newProduct}
                  checked={create}
                  onChange={setCreate}
                />
                {t.newProduct}
              </label>
            )}
            {create ? (
              <>
                <Input
                  label={t.code}
                  value={code}
                  maxLength={64}
                  onChange={(e) => setCode(e.target.value)}
                />
                <Input
                  label={t.name}
                  value={name}
                  maxLength={500}
                  onChange={(e) => setName(e.target.value)}
                />
                <label className="row">
                  <Checkbox
                    label={t.component}
                    checked={isComponent}
                    onChange={setComponent}
                  />
                  {t.component}
                </label>
              </>
            ) : (
              <Select
                label={t.product}
                value={sku || "none"}
                options={options}
                onChange={(v) => setSku(v === "none" ? "" : v)}
              />
            )}
            <Input
              label={t.factor}
              type="number"
              min="0.000001"
              step="0.000001"
              value={factor}
              onChange={(e) => setFactor(e.target.value)}
            />
          </>
        ) : (
          <>
            <p>{t.parts}</p>
            {parts.map((c, index) => (
              <div className="ff-part" key={index}>
                <Select
                  label={`${t.product} ${index + 1}`}
                  value={c.sku_id || "none"}
                  options={options.filter((o) => o.value !== sku)}
                  onChange={(v) =>
                    setParts((old) =>
                      old.map((p, i) =>
                        i === index
                          ? { ...p, sku_id: v === "none" ? "" : v }
                          : p,
                      ),
                    )
                  }
                />
                <Input
                  label={`${t.count} ${index + 1}`}
                  type="number"
                  min="1"
                  max="1000000"
                  step="1"
                  value={c.quantity}
                  onChange={(e) =>
                    setParts((old) =>
                      old.map((p, i) =>
                        i === index
                          ? { ...p, quantity: Number(e.target.value) }
                          : p,
                      ),
                    )
                  }
                />
                <Button
                  type="button"
                  onClick={() =>
                    setParts((old) => old.filter((_, i) => i !== index))
                  }
                >
                  {t.remove}
                </Button>
              </div>
            ))}
            <Button
              type="button"
              onClick={() =>
                setParts((old) => [...old, { sku_id: "", quantity: 1 }])
              }
            >
              {t.add}
            </Button>
          </>
        )}
        <Failure error={error} />
        <Button type="submit" variant="primary" disabled={!valid || pending}>
          {t.save}
        </Button>
      </FormSection>
    </form>
  );
}

function History({ row, products }: { row: Row; products: Row[] }) {
  const query = useQuery({
    queryKey: [...supplyKey, "ff-history", row.id, row.version],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/fulfillment/{identity}/history", {
          params: { path: { identity: text(row.id) } },
          signal,
        }),
      ),
  });
  return (
    <>
      <State query={query} />
      <Table label={t.history} headings={[t.history, t.before, t.after]}>
        {rows(query.data?.items).map((h) => (
          <tr key={text(h.id)}>
            <td>
              {actorLabel(text(h.actor_name, text(h.actor)))}
              <br />
              <time dateTime={text(h.at)}>
                {new Intl.DateTimeFormat("ru-RU", {
                  timeZone: "Europe/Moscow",
                  dateStyle: "short",
                  timeStyle: "short",
                }).format(new Date(text(h.at)))}
              </time>
            </td>
            <td>
              {h.before ? (
                <>
                  {statusLabel(record(h.before).status)}
                  <p>
                    {composition(
                      record(h.before).proposal,
                      products,
                      text(row.kind),
                    )}
                  </p>
                </>
              ) : (
                t.initial
              )}
            </td>
            <td>
              {statusLabel(record(h.after).status)}
              <p>
                {composition(
                  record(h.after).proposal,
                  products,
                  text(row.kind),
                )}
              </p>
            </td>
          </tr>
        ))}
      </Table>
      {query.data && !rows(query.data.items).length && <p>{t.historyEmpty}</p>}
    </>
  );
}
