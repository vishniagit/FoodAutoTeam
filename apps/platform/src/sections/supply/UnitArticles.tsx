import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Badge, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  Failure,
  State,
  rows,
  record,
  text,
  type Row,
} from "../../ui/Operations";
import { unitSync as t } from "../finance/unit-sync-copy";
import { UnitSyncTime } from "../finance/unit-sync-time";
import { ff } from "./fulfillment-copy";

const queryKey = ["platform", "unit-articles"];
export default function UnitArticles({ me }: { me: Me }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey,
    queryFn: () => result(api.GET("/v3/finance/unit-links")),
  });
  const [history, setHistory] = useState<Row>();
  const [saved, setSaved] = useState(false);
  const [search, setSearch] = useState(""),
    // Confirmed links are hidden by default: the list opens on what still needs a decision.
    [status, setStatus] = useState("pending"),
    [page, setPage] = useState(0);
  const products = rows(query.data?.products);
  const filtered = rows(query.data?.items).filter(
    (row) =>
      (status === "all" || row.status === status) &&
      `${text(row.name)} ${text(row.onec_code, "")}`
        .toLocaleLowerCase("ru")
        .includes(search.toLocaleLowerCase("ru")),
  );
  const mutation = useMutation({
    mutationFn: ({
      row,
      action,
      sku,
      factor,
    }: {
      row: Row;
      action: "confirm" | "reject";
      sku: string;
      factor: string;
    }) =>
      result(
        api.PATCH("/v3/finance/unit-links/{identity}", {
          params: { path: { identity: text(row.id) } },
          body: {
            version: Number(row.version),
            action,
            sku_id: sku || null,
            factor,
          },
        }),
      ),
    onSuccess: async () => {
      setSaved(true);
      await client.invalidateQueries({ queryKey });
      await client.invalidateQueries({
        queryKey: ["platform", "synchronizations"],
      });
    },
  });
  return (
    <div className="stack dashboard-gap">
      <State query={query} />
      <Failure error={mutation.error} />
      {saved && <p role="status">{t.saved}</p>}
      <div className="row p12-wrap">
        <Input
          label={ff.search}
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(0);
          }}
        />
        <Select
          label={ff.status}
          value={status}
          onChange={(value) => {
            setStatus(value);
            setPage(0);
          }}
          options={[
            { value: "all", label: ff.allStatuses },
            ...Object.entries(ff.statuses).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
        />
      </div>
      {query.data && !rows(query.data.items).length && <p>{t.noArticles}</p>}
      {query.data && !!rows(query.data.items).length && !filtered.length && (
        <p>{status === "pending" && !search ? ff.allDone : ff.empty}</p>
      )}
      <div className="ff-list">
        {filtered.slice(page * 20, (page + 1) * 20).map((row) => (
          <Article
            key={`${text(row.id)}:${text(row.version)}`}
            row={row}
            products={products}
            canWrite={me.permissions.includes("finance.write")}
            pending={mutation.isPending}
            save={(action, sku, factor) => {
              setSaved(false);
              mutation.mutate({ row, action, sku, factor });
            }}
            history={() => setHistory(row)}
          />
        ))}
      </div>
      {filtered.length > 20 && (
        <div className="row p12-wrap">
          <Button disabled={page === 0} onClick={() => setPage(page - 1)}>
            {t.previousPage}
          </Button>
          <span>
            {page * 20 + 1}–{Math.min((page + 1) * 20, filtered.length)} /{" "}
            {filtered.length}
          </span>
          <Button
            disabled={(page + 1) * 20 >= filtered.length}
            onClick={() => setPage(page + 1)}
          >
            {t.nextPage}
          </Button>
        </div>
      )}
      <Dialog
        open={!!history}
        onOpenChange={(open) => {
          if (!open) setHistory(undefined);
        }}
        title={t.decisionHistory}
        description={text(history?.name)}
      >
        {history && <History id={text(history.id)} products={products} />}
      </Dialog>
    </div>
  );
}

function Article({
  row,
  products,
  canWrite,
  pending,
  save,
  history,
}: {
  row: Row;
  products: Row[];
  canWrite: boolean;
  pending: boolean;
  save: (action: "confirm" | "reject", sku: string, factor: string) => void;
  history: () => void;
}) {
  const [sku, setSku] = useState(text(row.sku_id, "")),
    [factor, setFactor] = useState(text(row.factor, "1"));
  return (
    <article className="ff-decision">
      <h3>
        {text(row.name)} <small>{text(row.onec_code, "")}</small>
      </h3>
      <Badge tone={row.status === "pending" ? "warning" : "neutral"}>
        {ff.statuses[text(row.status) as keyof typeof ff.statuses] ??
          text(row.status)}
      </Badge>
      <p className="muted">{text(record(row.evidence).reason)}</p>
      {canWrite ? (
        <>
          <Select
            label={`${t.product}: ${text(row.name)}`}
            value={sku || "none"}
            onChange={(value) => setSku(value === "none" ? "" : value)}
            options={[
              { value: "none", label: t.choose },
              ...products.map((p) => ({
                value: text(p.id),
                label: `${text(p.code)} · ${text(p.name)}`,
              })),
            ]}
          />
          <Input
            label={`${t.factor}: ${text(row.name)}`}
            type="number"
            min="0.000001"
            step="0.000001"
            value={factor}
            onChange={(e) => setFactor(e.target.value)}
          />
          <div className="row p12-wrap">
            <Button
              disabled={pending || !sku || !(Number(factor) > 0)}
              onClick={() => save("confirm", sku, factor)}
            >
              {t.confirm}
            </Button>
            <Button
              disabled={pending}
              onClick={() => save("reject", sku, factor)}
            >
              {t.reject}
            </Button>
          </div>
        </>
      ) : (
        <p>
          {(products.find((p) => p.id === sku)?.name as string) ?? t.nothing} ×{" "}
          {factor}
        </p>
      )}
      <Button variant="ghost" onClick={history}>
        {t.decisionHistory}
      </Button>
    </article>
  );
}

function History({ id, products }: { id: string; products: Row[] }) {
  const query = useQuery({
    queryKey: [...queryKey, "history", id],
    queryFn: () =>
      result(
        api.GET("/v3/finance/unit-links/{identity}/history", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <>
      <State query={query} />
      {query.data && !rows(query.data.items).length && <p>{t.noHistory}</p>}
      {rows(query.data?.items).map((row) => (
        <div key={text(row.id)}>
          <UnitSyncTime value={row.at} /> ·{" "}
          {text(row.actor_name, text(row.actor))}
          <p>
            {ff.statuses[
              text(record(row.before).status) as keyof typeof ff.statuses
            ] ?? t.nothing}{" "}
            →{" "}
            {
              ff.statuses[
                text(record(row.after).status) as keyof typeof ff.statuses
              ]
            }
          </p>
          <p>
            {text(
              products.find((p) => p.id === record(row.after).sku_id)?.code,
              text(record(row.after).sku_id),
            )}{" "}
            × {text(record(row.after).factor)}
          </p>
        </div>
      ))}
    </>
  );
}
