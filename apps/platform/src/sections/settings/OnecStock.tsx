import { ImportLaunch } from "../imports/Wizard";
import { FormSection } from "../../ui/primitives";
import { breakIdentifiers } from "../../lib/format";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { paths } from "../../api/schema";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { p27 as t } from "../../i18n/p27";
import { Badge, Button, Card, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  State,
  Table,
  Value,
  record,
  rows,
  text,
} from "../../ui/Operations";
import { FreshnessBadge, StockReceipt } from "./OnecStatus";
import { copyPrivateText } from "./onec-model";
import "./p18.css";

export const onecKey = ["platform", "onec"] as const;
type Limits = NonNullable<
  paths["/v3/settings/onec-stock/freshness"]["put"]["requestBody"]
>["content"]["application/json"];
export default function OnecStock({ me }: { me: Me }) {
  const query = useQuery({
    queryKey: onecKey,
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/onec-stock", { signal })),
    refetchInterval: 60_000,
  });
  const client = useQueryClient();
  const [secret, setSecret] = useState<string>();
  const [copy, setCopy] = useState("");
  const [action, setAction] = useState<"issue" | "revoke">();
  const change = useMutation({
    gcTime: 0,
    mutationFn: async (operation: "issue" | "revoke") => {
      setSecret(undefined);
      setCopy("");
      if (operation === "issue") {
        const value = await result(api.POST("/v3/settings/onec-stock/key"));
        setSecret(value.key);
      } else await result(api.DELETE("/v3/settings/onec-stock/key"));
      // Never return the credential to TanStack's mutation cache.
    },
    onSuccess: async () => {
      setAction(undefined);
      await client.invalidateQueries({ queryKey: onecKey });
    },
  });
  const data = query.data;
  const key = record(data?.key),
    freshness = record(data?.freshness);
  const canWrite = me.permissions.includes("integrations.write");
  return (
    <div className="stack dashboard-gap p27-onec">
      <Card
        className="p18-card"
        title={t.title}
        aside={
          <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
        }
      >
        <div className="p27-body">
          <State query={query} />
          {data && (
            <>
              <h3>{t.key}</h3>
              <p>
                <Badge tone={data.key ? "success" : "neutral"}>
                  {data.key ? t.issued : t.noKey}
                </Badge>{" "}
                {Boolean(data.key) && (
                  <>
                    <code>{text(key.prefix)}…</code> ·{" "}
                    <DateValue value={key.created_at} time />
                  </>
                )}
              </p>
              <p>
                {t.request}: <DateValue value={key.last_used_at} time /> ·{" "}
                {t.received}:{" "}
                <DateValue value={freshness.last_received_at} time />
              </p>
              <FreshnessBadge value={freshness} />
              <StockReceipt value={data.warehouse_freshness} />
              <p>
                {t.rows}: <Value value={data.rows} reason={t.noData} /> ·{" "}
                {t.matched}: <Value value={data.matched} reason={t.noData} /> ·{" "}
                {t.unmatched}:{" "}
                <Value value={data.unmatched} reason={t.noData} />
              </p>
              <a className="p27-link" href="/supply?tab=warehouse">
                {t.openWarehouse}
              </a>
              {secret && (
                <div
                  role="status"
                  data-private="integration-key"
                  className="stack"
                >
                  <p>{t.once}</p>
                  <code className="p18-code">{secret}</code>
                  <div className="p18-actions">
                    <Button
                      onClick={() => void copyPrivateText(secret).then(setCopy)}
                    >
                      {t.copy}
                    </Button>
                    <Button
                      onClick={() => {
                        setSecret(undefined);
                        setCopy("");
                      }}
                    >
                      {t.close}
                    </Button>
                  </div>
                  {copy && <p>{copy}</p>}
                </div>
              )}
              {canWrite && (
                <div className="p18-actions">
                  <Button
                    disabled={change.isPending}
                    onClick={() => {
                      change.reset();
                      if (data.key) setAction("issue");
                      else change.mutate("issue");
                    }}
                  >
                    {data.key ? t.rotate : t.issue}
                  </Button>
                  {Boolean(data.key) && (
                    <Button
                      disabled={change.isPending}
                      onClick={() => {
                        change.reset();
                        setAction("revoke");
                      }}
                    >
                      {t.revoke}
                    </Button>
                  )}
                </div>
              )}
              <Failure error={change.error} />
            </>
          )}
        </div>
      </Card>
      {data && (
        <Card title={t.freshness}>
          <div className="p27-body">
            <p>{t.freshnessHint}</p>
            {canWrite ? (
              <FreshnessForm
                key={text(record(freshness.settings).version)}
                initial={record(freshness.settings) as Limits}
              />
            ) : (
              <p>
                {t.warning}: {text(record(freshness.settings).warning_hours)} ·{" "}
                {t.task}: {text(record(freshness.settings).task_hours)} ·{" "}
                {t.recipient}:{" "}
                {
                  t.roles[
                    record(freshness.settings)
                      .notification_role as keyof typeof t.roles
                  ]
                }
              </p>
            )}
          </div>
        </Card>
      )}
      <Card title={t.instruction}>
        <div className="p27-body">
          <p>
            {t.address}: <code>{breakIdentifiers(t.url)}</code>
          </p>
          <p>
            {t.oldAddress}: <code>{breakIdentifiers(t.oldUrl)}</code>
          </p>
          <p>{t.jsonHint}</p>
          <p>{t.semantics}</p>
          <pre
            className="p18-code"
            tabIndex={0}
            role="region"
            aria-label={t.instruction}
          >
            {t.example}
          </pre>
          <p>{t.errors}</p>
          <p>{t.fileHint}</p>
      {me.permissions.includes("procurement.write") && <ImportLaunch target="warehouse" />}
        </div>
      </Card>
      <Card title={t.history}>
        <div className="p27-body">
          {rows(data?.history).length ? (
            <Table
              label={t.history}
              headings={[t.asOf, t.source, t.rows, t.loaded]}
            >
              {rows(data?.history).map((row) => (
                <tr key={text(row.id)}>
                  <th scope="row">
                    <DateValue value={row.as_of} />
                  </th>
                  <td>
                    {t.sources[row.source as keyof typeof t.sources] ??
                      text(row.source)}
                  </td>
                  <td>
                    <Value value={row.rows} />
                  </td>
                  <td>
                    <DateValue value={row.loaded_at} time />
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <p className="muted">{t.noData}</p>
          )}
        </div>
      </Card>
      <Dialog
        open={!!action}
        onOpenChange={(open) => {
          if (!open && !change.isPending) setAction(undefined);
        }}
        title={action === "revoke" ? t.revoke : t.rotate}
        description={action === "revoke" ? t.revokeHint : t.rotateHint}
      >
        <Failure error={change.error} />
        <Button
          disabled={change.isPending}
          onClick={() => action && change.mutate(action)}
        >
          {t.confirm}
        </Button>
        <Button
          disabled={change.isPending}
          onClick={() => setAction(undefined)}
        >
          {t.cancel}
        </Button>
      </Dialog>
    </div>
  );
}

function FreshnessForm({ initial }: { initial: Limits }) {
  const [value, setValue] = useState(initial);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      result(api.PUT("/v3/settings/onec-stock/freshness", { body: value })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["platform", "supply"] });
      await client.invalidateQueries({ queryKey: onecKey });
    },
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <FormSection>
        <Input
          label={t.warning}
          type="number"
          min={1}
          max={720}
          required
          value={value.warning_hours}
          onChange={(e) => {
            save.reset();
            setValue((v) => ({ ...v, warning_hours: Number(e.target.value) }));
          }}
        />
        <Input
          label={t.task}
          type="number"
          min={(value.warning_hours ?? 24) + 1}
          max={1440}
          required
          value={value.task_hours}
          onChange={(e) => {
            save.reset();
            setValue((v) => ({ ...v, task_hours: Number(e.target.value) }));
          }}
        />
        <Select
          label={t.recipient}
          value={value.notification_role ?? "buyer"}
          options={Object.entries(t.roles).map(([value, label]) => ({
            value,
            label,
          }))}
          onChange={(role) => {
            save.reset();
            setValue((v) => ({
              ...v,
              notification_role: role as Limits["notification_role"],
            }));
          }}
        />
        <Failure error={save.error} />
        <Button
          type="submit"
          disabled={
            save.isPending ||
            (value.task_hours ?? 48) <= (value.warning_hours ?? 24)
          }
        >
          {t.save}
        </Button>
        {save.isSuccess && <p role="status">{t.saved}</p>}
      </FormSection>
    </form>
  );
}
