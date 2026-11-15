import { useState, type ComponentProps } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Checkbox, Input, Select } from "../../ui/primitives";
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
import { f1 as t } from "./f1-copy";

type Selection = Record<string, { sku_id: string; factor: string }>;
export default function OnecMatching({
  me,
  warehouse,
}: {
  me: Me;
  warehouse: Row;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...supplyKey, "matching"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/warehouse/matching", { signal })),
  });
  const movements = useQuery({
    queryKey: [...supplyKey, "movements"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/warehouse/movements", { signal })),
  });
  const [search, setSearch] = useState("");
  const [showMatched, setShowMatched] = useState(false);
  const [selected, setSelected] = useState<Selection>({});
  const [confirmed, setConfirmed] = useState(false);
  const [reason, setReason] = useState("");
  const [excluded, setExcluded] = useState<string[] | null>(null);
  const canWrite = me.permissions.includes("procurement.write");
  const view = record(query.data),
    articles = rows(view.items),
    products = rows(view.products);
  const shown = articles.filter((a) => showMatched || !record(a.sku).id);
  const filtered = products.filter((p) =>
    `${text(p.code)} ${text(p.name)}`
      .toLocaleLowerCase("ru")
      .includes(search.toLocaleLowerCase("ru")),
  );
  const refresh = async () => {
    setSelected({});
    setConfirmed(false);
    setExcluded(null);
    await Promise.all([
      client.invalidateQueries({ queryKey: supplyKey }),
      client.invalidateQueries({ queryKey: ["platform", "products"] }),
      client.invalidateQueries({ queryKey: ["platform", "onec"] }),
    ]);
  };
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/supply/warehouse/matching", {
          body: {
            matching_hash: text(view.matching_hash),
            items: Object.entries(selected)
              .filter(([, v]) => v.sku_id)
              .map(([code, v]) => ({
                code,
                sku_id: v.sku_id,
                factor: v.factor,
              })),
          },
        }),
      ),
    onSuccess: refresh,
  });
  const policy = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/supply/warehouse/policy", {
          body: {
            version: Number(warehouse.settings_version ?? 0),
            excluded_warehouses: excluded ?? [],
          },
        }),
      ),
    onSuccess: refresh,
  });
  const rollback = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/warehouse/rollback", {
          body: { snapshot_id: text(record(warehouse.snapshot).id), reason },
        }),
      ),
    onSuccess: refresh,
  });
  const account = useMutation({
    mutationFn: (identity: string) =>
      result(
        api.POST("/v3/supply/warehouse/movements/{identity}/accounted", {
          params: { path: { identity } },
          body: { snapshot_id: text(record(warehouse.snapshot).id), reason },
        }),
      ),
    onSuccess: refresh,
  });
  const change = (code: string, value: { sku_id: string; factor: string }) => {
    setSelected((old) => ({ ...old, [code]: value }));
    setConfirmed(false);
  };
  return (
    <Card title={t.mapping} className="f1-matching">
      <p className="muted">{t.master}</p>
      <State query={query} />
      {query.data && (
        <>
          <Input
            label={t.search}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <p className="muted">{t.factorHint}</p>
          {canWrite && (
            <Button
              onClick={() => {
                setConfirmed(false);
                setSelected(
                  Object.fromEntries(
                    articles
                      .filter(
                        (a) => !record(a.sku).id && rows(a.suggestions).length,
                      )
                      .map((a) => [
                        text(a.code),
                        {
                          sku_id: text(rows(a.suggestions)[0].id),
                          factor: "1",
                        },
                      ]),
                  ),
                );
              }}
            >
              {t.propose}
            </Button>
          )}
          <Choice
            label={t.showMatched}
            checked={showMatched}
            onChange={setShowMatched}
          />
          {!articles.length ? (
            <p>{t.empty}</p>
          ) : !shown.length ? (
            <p>{t.noUnmatched}</p>
          ) : (
            <Table
              label={t.mapping}
              headings={[t.selectLink, t.code, t.quantity, t.product, t.factor]}
            >
              {shown.map((a) => {
                const code = text(a.code),
                  current = selected[code] ?? {
                    sku_id: text(record(a.sku).id, ""),
                    factor: text(a.factor, "1"),
                  };
                const sku = products.find((p) => p.id === current.sku_id);
                const options = [
                  ...new Map(
                    [
                      ...filtered,
                      ...products.filter((p) => p.id === current.sku_id),
                    ].map((p) => [text(p.id), p]),
                  ).values(),
                ];
                return (
                  <tr key={code}>
                    <td>
                      <fieldset disabled={!canWrite || !current.sku_id}>
                        <Checkbox
                          label={`${t.selectLink}: ${code}`}
                          checked={!!selected[code]?.sku_id}
                          onChange={(checked) => {
                            if (checked) change(code, current);
                            else {
                              setSelected((old) => {
                                const next = { ...old };
                                delete next[code];
                                return next;
                              });
                              setConfirmed(false);
                            }
                          }}
                        />
                      </fieldset>
                    </td>
                    <th scope="row">
                      {code}
                      <small>{text(a.name_1c)}</small>
                    </th>
                    <td>
                      <Value value={a.total} />
                    </td>
                    <td>
                      {canWrite ? (
                        <Select
                          label={`${t.product}: ${code}`}
                          value={current.sku_id || "unmatched"}
                          onChange={(sku_id) =>
                            change(code, {
                              ...current,
                              sku_id: sku_id === "unmatched" ? "" : sku_id,
                            })
                          }
                          options={[
                            { value: "unmatched", label: t.choose },
                            ...options.map((p) => ({
                              value: text(p.id),
                              label: `${text(p.code)} · ${text(p.name)}`,
                            })),
                          ]}
                        />
                      ) : (
                        text(record(a.sku).name)
                      )}
                      {sku && rows(sku.components).length > 0 && (
                        <p>
                          {t.composition}:{" "}
                          {rows(sku.components)
                            .map(
                              (c) =>
                                `${text(products.find((p) => p.id === c.component_id)?.name, text(c.component_id))} × ${text(c.quantity)}`,
                            )
                            .join(", ")}
                        </p>
                      )}
                      {sku && (
                        <a
                          href={`/products/${encodeURIComponent(text(sku.id))}`}
                        >
                          {t.editComposition}
                        </a>
                      )}
                    </td>
                    <td>
                      {canWrite ? (
                        <Input
                          label={`${t.factor}: ${code}`}
                          type="number"
                          min="0.000001"
                          step="0.000001"
                          value={current.factor}
                          onChange={(e) =>
                            change(code, {
                              ...current,
                              factor: e.target.value,
                            })
                          }
                        />
                      ) : (
                        text(a.factor)
                      )}
                    </td>
                  </tr>
                );
              })}
            </Table>
          )}
          {canWrite && (
            <>
              <Choice
                label={t.confirmation}
                checked={confirmed}
                onChange={setConfirmed}
              />
              <Button
                variant="primary"
                disabled={
                  !confirmed ||
                  !Object.values(selected).some((v) => v.sku_id) ||
                  Object.values(selected).some(
                    (v) => v.sku_id && !(Number(v.factor) > 0),
                  ) ||
                  save.isPending
                }
                onClick={() => save.mutate()}
              >
                {t.save}
              </Button>
            </>
          )}
          <Failure error={save.error} />
          {save.isSuccess && <p role="status">{t.done}</p>}
        </>
      )}
      <h3>{t.warehouses}</h3>
      {rows(warehouse.warehouses).map((w) => (
        <fieldset key={text(w.name)} disabled={!canWrite || policy.isPending}>
          <Choice
            label={text(w.name)}
            checked={
              !(
                excluded ??
                rows(warehouse.warehouses)
                  .filter((v) => v.included === false)
                  .map((v) => text(v.name))
              ).includes(text(w.name))
            }
            onChange={(checked) =>
              setExcluded((old) => {
                const list =
                  old ??
                  rows(warehouse.warehouses)
                    .filter((v) => v.included === false)
                    .map((v) => text(v.name));
                return checked
                  ? list.filter((v) => v !== w.name)
                  : [...list, text(w.name)];
              })
            }
          />
        </fieldset>
      ))}
      {canWrite && (
        <Button
          disabled={excluded === null || policy.isPending}
          onClick={() => policy.mutate()}
        >
          {t.applyWarehouses}
        </Button>
      )}
      <Failure error={policy.error} />
      <h3>{t.pending}</h3>
      <Failure error={movements.error} />
      {canWrite && (
        <Input
          label={t.reconcileReason}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      )}
      <Table label={t.pending} headings={[t.product, t.quantity, t.pending]}>
        {rows(record(movements.data).items).map((m) => (
          <tr key={text(m.id)}>
            <th scope="row">
              {text(
                products.find((p) => p.id === m.sku_id)?.name,
                text(m.sku_id),
              )}
              <small>{text(m.reference)}</small>
            </th>
            <td>
              <Value value={m.quantity} />
            </td>
            <td>
              {canWrite && (
                <Button
                  disabled={
                    reason.trim().length < 3 ||
                    account.isPending ||
                    m.snapshot_id === record(warehouse.snapshot).id
                  }
                  onClick={() => account.mutate(text(m.id))}
                >
                  {t.accounted}
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      <Failure error={account.error} />
      {me.roles.includes("admin") && (
        <>
          <Input
            label={t.rollbackReason}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <Button
            disabled={
              reason.trim().length < 3 ||
              rollback.isPending ||
              !record(warehouse.snapshot).id
            }
            onClick={() => rollback.mutate()}
          >
            {t.rollback}
          </Button>
          <Failure error={rollback.error} />
        </>
      )}
    </Card>
  );
}

function Choice(props: ComponentProps<typeof Checkbox>) {
  return (
    <label className="row f1-choice">
      <Checkbox {...props} />
      <span>{props.label}</span>
    </label>
  );
}
