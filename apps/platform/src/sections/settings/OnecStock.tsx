import { useState, type FormEvent } from "react";
import { breakIdentifiers } from "../../lib/format";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { paths } from "../../api/schema";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { p27 as t } from "../../i18n/p27";
import {
  Badge,
  Button,
  Card,
  FormSection,
  Input,
  Select,
} from "../../ui/primitives";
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
  type Row,
} from "../../ui/Operations";
import { WarehouseReceipt } from "./OnecStatus";
import { copyPrivateText } from "./onec-model";
import { moscowToday } from "../supply/f1-copy";
import "./p18.css";

export const onecKey = ["platform", "onec"] as const;
type Limits = NonNullable<
  paths["/v3/settings/onec-stock/freshness"]["put"]["requestBody"]
>["content"]["application/json"];

export default function OnecStock({
  me,
  warehouse = false,
}: {
  me: Me;
  warehouse?: boolean;
}) {
  const query = useQuery({
    queryKey: onecKey,
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/onec-stock", { signal })),
    enabled: me.permissions.includes("integrations.read"),
    refetchInterval: 60_000,
  });
  const client = useQueryClient();
  const [secret, setSecret] = useState<string>();
  const [copy, setCopy] = useState("");
  const [action, setAction] = useState<"issue" | "revoke">();
  const [check, setCheck] = useState(false);
  const canWrite = me.permissions.includes("integrations.write");
  const change = useMutation({
    gcTime: 0,
    mutationFn: async (operation: "issue" | "revoke") => {
      setSecret(undefined);
      setCopy("");
      if (operation === "issue") {
        const value = await result(api.POST("/v3/settings/onec-stock/key"));
        setSecret(value.key);
      } else await result(api.DELETE("/v3/settings/onec-stock/key"));
    },
    onSuccess: async () => {
      setAction(undefined);
      await client.invalidateQueries({ queryKey: onecKey });
    },
  });
  const data = query.data;
  const key = record(data?.key);
  const receipt = record(data?.last_load);
  const freshness = record(data?.freshness);
  const limits = record(freshness.settings);
  const hours = Number(limits.warning_hours ?? 24);
  const active = Boolean(data?.key_active ?? data?.key);
  return (
    <div className="stack dashboard-gap p27-onec">
      <Card
        title={warehouse ? t.origin : t.settingsTitle}
        aside={
          query.isEnabled && (
            <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
          )
        }
        footer={
          query.isEnabled &&
          (warehouse ? (
            <a className="p27-link" href="/settings/onec">
              {t.openSettings}
            </a>
          ) : (
            <a className="p27-link" href="/supply?tab=warehouse">
              {t.openWarehouse}
            </a>
          ))
        }
      >
        <div className="p27-body">
          <p>
            {t.push} {t.pushFrequency(hours)}
          </p>
          {query.isEnabled && <State query={query} />}
          {data && (
            <>
              <h3>{t.warehouseReceipt}</h3>
              <WarehouseReceipt value={data.warehouse_freshness} />
              <h3>{t.connection}</h3>
              {!active && <p className="muted">{canWrite ? t.setupStockKey : t.askStockKey}</p>}
              <div className="p27-receipt">
                <Badge tone={active ? "success" : "neutral"}>
                  {active ? t.issued : t.noKey}
                </Badge>
                {Boolean(key.prefix) && <code>{text(key.prefix)}…</code>}
                {Boolean(key.created_at) && (
                  <span>
                    {t.created}: <DateValue value={key.created_at} time zone="Europe/Moscow" />
                  </span>
                )}
                {active && (
                  <span>
                    {t.request}:{" "}
                    <DateValue
                      value={freshness.last_request_at ?? key.last_used_at}
                      time zone="Europe/Moscow"
                    />
                  </span>
                )}
              </div>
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
                      if (active) setAction("issue");
                      else change.mutate("issue");
                    }}
                  >
                    {active ? t.rotate : t.issue}
                  </Button>
                  {active && (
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
                  <Button onClick={() => setCheck(true)}>{t.checkKey}</Button>
                </div>
              )}
              <Failure error={change.error} />
              <h3>{t.lastReceipt}</h3>
              {data.last_load ? (
                <div className="p27-receipt">
                  <span>
                    {t.loaded}:{" "}
                    <DateValue
                      value={freshness.last_received_at ?? receipt.loaded_at}
                      time zone="Europe/Moscow"
                    />
                  </span>
                  <span>
                    {t.asOf}: <DateValue value={receipt.as_of} />
                  </span>
                  <span>
                    {t.positions}: <Value value={receipt.articles ?? receipt.rows} />
                  </span>
                  <span>
                    {t.units}: <Value value={receipt.total} />
                  </span>
                </div>
              ) : (
                <p className="muted">{t.noData}</p>
              )}
              <p className="muted">{t.utc}</p>
            </>
          )}
        </div>
      </Card>
      {data && <Attempts values={rows(data.attempts)} />}
      <section id="onec-instructions"><Instructions hours={hours} /></section>
      {!warehouse && data && (
        <>
          <Card title={t.freshness}>
            <div className="p27-body">
              <p>{t.freshnessHint}</p>
              {canWrite ? (
                <FreshnessForm
                  key={text(limits.version)}
                  initial={limits as Limits}
                />
              ) : (
                <p>
                  {t.warning}: {hours} · {t.task}: {text(limits.task_hours)} ·{" "}
                  {t.recipient}:{" "}
                  {t.roles[limits.notification_role as keyof typeof t.roles]}
                </p>
              )}
            </div>
          </Card>
          <Card title={t.history}>
            <div className="p27-body">
              {rows(data.history).length ? (
                <Table
                  label={t.history}
                  headings={[t.asOf, t.source, t.rows, t.loaded]}
                >
                  {rows(data.history).map((row) => (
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
                        <DateValue value={row.loaded_at} time zone="Europe/Moscow" />
                      </td>
                    </tr>
                  ))}
                </Table>
              ) : (
                <p className="muted">{t.noData}</p>
              )}
            </div>
          </Card>
        </>
      )}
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
      <Dialog
        open={check}
        onOpenChange={setCheck}
        title={t.checkKey}
        description={t.checkKeyHint}
      >
        {check && <KeyCheck />}
      </Dialog>
    </div>
  );
}

function KeyCheck() {
  const [feedback, setFeedback] = useState<{ ok: boolean; detail: string }>();
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const key = String(
      new FormData(event.currentTarget).get("integrationKey") ?? "",
    ).trim();
    event.currentTarget.reset();
    setBusy(true);
    setFeedback(undefined);
    try {
      setFeedback(
        await result(
          api.POST("/v3/settings/onec-stock/check-key", {
            params: { header: { "X-Integration-Key": key } },
          }),
        ),
      );
    } catch (error) {
      setFeedback({
        ok: false,
        detail: error instanceof Error ? error.message : t.checkFailed,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={(event) => void submit(event)}>
      <Input
        label={t.checkKeyInput}
        type="password"
        name="integrationKey"
        autoComplete="off"
        maxLength={200}
        required
      />
      <Button type="submit" disabled={busy}>
        {t.checkKey}
      </Button>
      {feedback && (
        <p role={feedback.ok ? "status" : "alert"}>{feedback.detail}</p>
      )}
    </form>
  );
}

function Attempts({ values }: { values: Row[] }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <Card
      title={t.attempts}
      footer={
        values.length > 5 && (
          <Button
            onClick={() => setExpanded(!expanded)}
            aria-expanded={expanded}
          >
            {expanded ? t.hideAttempts : t.showAttempts}
          </Button>
        )
      }
    >
      {!values.length ? (
        <p className="p27-body muted">{t.noAttempts}</p>
      ) : (
        <ol className="p27-attempts">
          {values.slice(0, expanded ? 50 : 5).map((row) => (
            <li key={text(row.id)}>
              <div className="p27-receipt">
                <Badge tone={Number(row.status) < 300 ? "success" : "warning"}>
                  {text(row.status)}
                </Badge>
                <strong>{text(row.reason)}</strong>
              </div>
              <div className="p27-receipt muted">
                <DateValue value={row.created_at} time zone="Europe/Moscow" />
                <code aria-label={t.resultCode}>{text(row.code)}</code>
                {row.key_prefix != null && <code>{text(row.key_prefix)}…</code>}
                {row.as_of != null && (
                  <span>
                    {t.asOf}: <DateValue value={row.as_of} />
                  </span>
                )}
                {row.row_count != null && (
                  <span>
                    {t.rows}: <Value value={row.row_count} />
                  </span>
                )}
                {row.size_bytes != null && (
                  <span>
                    {t.size}: <Value value={row.size_bytes} />
                  </span>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function Instructions({ hours }: { hours: number }) {
  const [feedback, setFeedback] = useState("");
  const day = moscowToday();
  const json = t.example(day);
  const csv = t.fileExample(day.split("-").reverse().join("."));
  const instruction = [
    `POST ${t.url}`,
    t.jsonHint,
    t.pushFrequency(hours),
    t.semantics,
    json,
    t.errors,
    t.fileHint,
    csv,
  ].join("\n\n");
  return (
    <Card
      title={t.instruction}
      footer={
        <Button
          onClick={() => void copyPrivateText(instruction).then(setFeedback)}
        >
          {t.copyInstructions}
        </Button>
      }
    >
      <div className="p27-body">
        <p>
          <code>{breakIdentifiers(t.url)}</code>
        </p>
        <p>{t.jsonHint}</p>
        <p>{t.semantics}</p>
        <details>
          <summary>JSON</summary>
          <pre className="p18-code">{json}</pre>
        </details>
        <p>{t.errors}</p>
        <p>{t.fileHint}</p>
        <details>
          <summary>{t.fileExampleLabel}</summary>
          <pre className="p18-code">{csv}</pre>
        </details>
        {feedback && <p role="status">{feedback}</p>}
      </div>
    </Card>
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
          hint="Через сколько часов без актуального снимка показать предупреждение."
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
          hint="Через сколько часов создать задачу получателю. Этот срок должен быть больше срока предупреждения."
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
