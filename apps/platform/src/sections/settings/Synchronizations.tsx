import { t as settingsCopy } from "./p18-copy";
import { DataWarning } from "../../ui/DataWarning";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { attentionOf } from "../../explain/model";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Checkbox, Badge, type Tone } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  Failure,
  State,
  Table,
  Value,
  rows,
  record,
  numeric,
  text,
  type Row,
} from "../../ui/Operations";
import { unitSync as t } from "../finance/unit-sync-copy";
import { UnitSyncTime } from "../finance/unit-sync-time";
import Streams from "./Streams";
import { WarehouseReceipt } from "./OnecStatus";
import "../supply/fulfillment.css";
import { date, money } from "../../lib/format";
import { f } from "../finance/copy";
import { monthLabel } from "../finance/model";

export const syncKey = ["platform", "synchronizations"];
const label = (value: unknown) =>
  t.states[text(value) as keyof typeof t.states] ?? text(value);
function sourceTone(status: unknown): Tone {
  switch (text(status)) {
    case "failed": return "danger";
    case "needs_review":
    case "needs_initial_review": return "warning";
    case "running":
    case "queued": return "info";
    case "ready": return "success";
    default: return "neutral";
  }
}
export default function Synchronizations({ me }: { me: Me }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: syncKey,
    queryFn: () => result(api.GET("/v3/settings/synchronizations")),
    refetchInterval: 15000,
  });
  const warehouse = useQuery({
    queryKey: [...syncKey, "warehouse"],
    queryFn: () => result(api.GET("/v3/settings/onec-stock")),
  });
  const [history, setHistory] = useState<Row>(),
    [preview, setPreview] = useState<string>();
  const sync = useMutation({
    mutationFn: (row: Row) =>
      result(
        api.POST("/v3/finance/linked-sources/{identity}/sync", {
          params: { path: { identity: text(row.id) } },
          body: {
            version: Number(row.version),
            request_key: crypto.randomUUID(),
          },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: syncKey }),
  });
  return (
    <>
      <Card title={settingsCopy.schedule}>
        <p className="muted">{settingsCopy.scheduleHint}</p>
        <State query={query} />
        <Failure error={sync.error} />
        {sync.isSuccess && <p role="status">{t.queued}</p>}
        {query.data && !rows(query.data.items).length && <DataWarning title={settingsCopy.noSources} impact={settingsCopy.noSourcesImpact} action={<>{settingsCopy.askSource} <a href="/help?section=settings#settings-synchronizations">{settingsCopy.sourceHelp}</a></>} />}
        <div className="ff-list sync-source-list">
          {rows(query.data?.items).map((row) => (
            <article className="ff-decision sync-source" key={text(row.id)}>
              <div className="sync-source-heading">
                <h3>{text(row.name)}</h3>
                <Badge tone={sourceTone(row.status)}>{label(row.status)}</Badge>
              </div>
              <dl className="sync-source-details">
                <div>
                  <dt>{t.success}</dt>
                  <dd><UnitSyncTime value={row.last_success_at} /></dd>
                </div>
                <div>
                  <dt>{t.next}</dt>
                  <dd><UnitSyncTime value={row.next_run_at} /></dd>
                </div>
                <div className="sync-source-error" data-failed={!!row.last_error_code}>
                  <dt>{t.error}</dt>
                  <dd>
                    {t.errors[
                      text(row.last_error_code) as keyof typeof t.errors
                    ] ??
                      (row.last_error_code
                        ? t.errors.source_processing_failed
                        : "—")}
                  </dd>
                </div>
              </dl>
              <div className="row p12-wrap sync-source-actions">
                {me.permissions.includes("finance.write") &&
                  row.can_review === true && (
                    <Button
                      disabled={
                        sync.isPending ||
                        ["running", "queued"].includes(text(row.status))
                      }
                      onClick={() => sync.mutate(row)}
                    >
                      {t.now}
                    </Button>
                  )}
                <Button onClick={() => setHistory(row)}>{t.history}</Button>
                {!!row.latest_run_id && (
                  <Button onClick={() => setPreview(text(row.latest_run_id))}>
                    {t.preview}
                  </Button>
                )}
                {row.profile === "unit_economics_v1" && (
                  <a href="/supply?tab=fulfillment">{t.reviewLinks}</a>
                )}
              </div>
            </article>
          ))}
        </div>
      </Card>
      <Card title={settingsCopy.warehouseReceipt}>
        <State query={warehouse} />
        {warehouse.data && <WarehouseReceipt value={warehouse.data.warehouse_freshness} settingsLink />}
        <p>{settingsCopy.pushSource}</p>
      </Card>
      <Streams me={me} />
      <Dialog
        open={!!history}
        onOpenChange={(open) => {
          if (!open) setHistory(undefined);
        }}
        title={t.history}
        description={text(history?.name)}
      >
        {history && (
          <Runs
            source={text(history.id)}
            open={(id) => {
              setHistory(undefined);
              setPreview(id);
            }}
          />
        )}
      </Dialog>
      <Dialog
        open={!!preview}
        onOpenChange={(open) => {
          if (!open) setPreview(undefined);
        }}
        title={t.preview}
        description={t.hint}
      >
        {preview && (
          <Preview
            id={preview}
            canWrite={me.permissions.includes("finance.write")}
          />
        )}
      </Dialog>
    </>
  );
}

function Runs({
  source,
  open,
}: {
  source: string;
  open: (id: string) => void;
}) {
  const query = useQuery({
    queryKey: [...syncKey, source, "runs"],
    queryFn: () =>
      result(
        api.GET("/v3/finance/linked-sources/{identity}/runs", {
          params: { path: { identity: source } },
        }),
      ),
  });
  const attention = useAttentionFilter(rows(query.data?.jobs), (row) => !!attentionOf(row.attention));
  return (
    <>
      <State query={query} />
      {query.data && <ExplainValue request={countRequest("synchronizations", { view: "linked_runs", stream: source })}>
        {rows(query.data.jobs).length}
      </ExplainValue>}
      <AttentionFilter {...attention.controls} />
      {query.data && !rows(query.data.jobs).length && <p>{t.noHistory}</p>}
      <Table
        label={t.history}
        headings={[t.date, t.status, t.error, t.preview]}
      >
        {attention.rows.map((row) => (
          <tr key={text(row.id)}>
            <td>
              <UnitSyncTime value={row.created_at} />
            </td>
            <td><ExplainValue attention={attentionOf(row.attention)}>{label(row.state)}</ExplainValue></td>
            <td>
              {row.error_code
                ? (t.errors[text(row.error_code) as keyof typeof t.errors] ??
                  t.errors.source_processing_failed)
                : "—"}
            </td>
            <td>
              {!!row.run_id && (
                <Button onClick={() => open(text(row.run_id))}>
                  {t.preview}
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </>
  );
}

function Preview({ id, canWrite }: { id: string; canWrite: boolean }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...syncKey, "preview", id],
    queryFn: () =>
      result(
        api.GET("/v3/finance/source-runs/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <>
      <State query={query} />
      {query.data && (
        <Review
          key={`${id}:${text(query.data.preview_hash)}`}
          data={query.data}
          id={id}
          canWrite={canWrite}
          refresh={async () => {
            await client.invalidateQueries({ queryKey: syncKey });
            await client.invalidateQueries({
              queryKey: ["platform", "finance"],
            });
          }}
        />
      )}
    </>
  );
}

function Review({
  data,
  id,
  canWrite,
  refresh,
}: {
  data: Row;
  id: string;
  canWrite: boolean;
  refresh: () => Promise<void>;
}) {
  const [selected, setSelected] = useState<string[]>(
    rows(data.rows)
      .filter((row) => row.selected_default)
      .map((row) => text(row.id)),
  );
  const [activate, setActivate] = useState(false);
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/finance/source-runs/{identity}/apply", {
          params: { path: { identity: id } },
          body: {
            source_version: Number(data.source_version),
            preview_hash: text(data.preview_hash),
            selected_rows: selected,
            activate,
            request_key: crypto.randomUUID(),
          },
        }),
      ),
    onSuccess: refresh,
  });
  const valueText = (value: unknown) =>
    Object.entries(record(value))
      .filter(([key]) => key in t.fields)
      .map(([key, value]) => {
        const display =
          value == null
            ? t.nothing
            : ["paid_on", "period"].includes(key)
              ? date(text(value))
              : numeric(value) !== null
                ? money(numeric(value))
                : text(value);
        return `${t.fields[key as keyof typeof t.fields]}: ${display}`;
      })
      .join("; ");
  return (
    <div className="stack dashboard-gap">
      <a href="/supply?tab=fulfillment">{t.reviewLinks}</a>
      <Table
        label={t.preview}
        headings={[
          t.select,
          t.field,
          t.type,
          t.month,
          t.status,
          t.before,
          t.after,
        ]}
      >
        {rows(data.rows).map((row) => (
          <tr key={text(row.id)}>
            <td>
              <fieldset
                disabled={
                  !canWrite ||
                  !row.can_apply ||
                  !!data.stale ||
                  mutation.isPending
                }
              >
                <Checkbox
                  label={`${t.select}: ${text(row.article, text(row.id))}${row.provider ? ` · ${f.providers[text(row.provider) as keyof typeof f.providers] ?? text(row.provider)}` : ""}`}
                  checked={selected.includes(text(row.id))}
                  onChange={(checked) =>
                    setSelected((old) =>
                      checked
                        ? [...old, text(row.id)]
                        : old.filter((v) => v !== row.id),
                    )
                  }
                />
              </fieldset>
            </td>
            <th scope="row">
              {text(row.article, text(record(row.after).category))}
            </th>
            <td>
              {t.sources[text(row.kind) as keyof typeof t.sources] ??
                text(row.target_type)}
              {!!row.provider && (
                <>
                  {" "}
                  ·{" "}
                  {f.providers[
                    text(row.provider) as keyof typeof f.providers
                  ] ?? text(row.provider)}
                </>
              )}
            </td>
            <td>
              {monthLabel(
                text(row.month, text(record(row.after).period, "")).slice(0, 7),
              )}
            </td>
            <td>
              {t.actions[text(row.action) as keyof typeof t.actions] ??
                text(row.action)}{" "}
              ·{" "}
              {t.reasons[text(row.reason) as keyof typeof t.reasons] ??
                text(row.reason, "")}
            </td>
            <td>{valueText(row.before)}</td>
            <td>
              {valueText(row.values ?? row.after)}
              {!!rows(record(row.source).issues).length && (
                <details>
                  <summary>{t.formulaErrors}</summary>
                  {rows(record(row.source).issues).map((issue, i) => (
                    <p key={i}>{text(issue.code)}</p>
                  ))}
                </details>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {canWrite && data.can_apply === true && (
        <>
          <Checkbox
            label={t.activate}
            showLabel
            checked={activate}
            onChange={setActivate}
          />
          <Button
            disabled={mutation.isPending || (!selected.length && !activate)}
            onClick={() => mutation.mutate()}
          >
            {t.accept}
          </Button>
        </>
      )}
      <Failure error={mutation.error} />
      {mutation.isSuccess && <p role="status">{t.applied}</p>}
      {!!rows(data.reconciliation).length && (
        <>
          <h3>{t.comparison}</h3>
          <p>{t.readOnly}</p>
          <Table
            label={t.comparison}
            headings={[t.field, t.file, t.system, t.difference]}
          >
            {rows(data.reconciliation).map((row, index) => (
              <tr key={index}>
                <th scope="row">{text(row.article)}</th>
                {["file", "system", "difference"].map((kind) => (
                  <td key={kind}>
                    {["commission", "acquiring", "logistics"].map((k) => (
                      <div key={k}>
                        <Value
                          value={record(row[kind])[k]}
                          reason={text(row.reason, t.missing)}
                        />
                      </div>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </Table>
        </>
      )}
    </div>
  );
}
