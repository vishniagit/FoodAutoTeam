import { useScreenParams } from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { RequestConnection } from "./ConnectionRequests";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { attentionOf } from "../../explain/model";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { FormSection } from "../../ui/primitives";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import { Button, Card, EmptyState, Input, Switch } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { t } from "./p18-copy";
import { adminKey } from "./p18-model";
import { calculations as limitsCopy } from "./calculation-copy";
import LocalStreams from "./LocalStreams";
import { StreamState } from "./Freshness";
import { canRetry } from "../../ui/RequestState";
import "./p18.css";

export default function Streams({ me, integrations }: {
  me: Me;
  integrations?: components["schemas"]["Integrations"];
}) {
  const focus = useScreenParams().get("stream");
  const active = useScreenActive();
  const focusTarget = useRef<HTMLTableRowElement>(null);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...adminKey, "streams"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/streams", { signal })),
    staleTime: 60_000,
  });
  useEffect(() => {
    if (!active || !focus || !query.isSuccess) return;
    const frame = requestAnimationFrame(() => {
      focusTarget.current?.scrollIntoView({ block: "center", inline: "nearest" });
      focusTarget.current?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [active, focus, query.isSuccess]);
  const connections = new Map(integrations?.streams.map((stream) => [stream.id, stream]));
  const requestLimits = rows(query.data?.request_limits);
  const jobs = useAttentionFilter(rows(query.data?.jobs), (job) => !!attentionOf(job.attention));
  const [selection, setSelection] = useState<{
    stream: Row;
    account: Row;
    capture: boolean;
  }>();
  const [enabled, setEnabled] = useState(false),
    [interval, setInterval] = useState("60");
  const [since, setSince] = useState(new Date().toISOString().slice(0, 10)),
    [until, setUntil] = useState(since);
  const mutation = useMutation({
    mutationFn: async () => {
      if (!selection) return;
      const { stream, account, capture } = selection;
      return capture
        ? result(
            api.POST("/v3/settings/accounts/{identity}/capture", {
              params: { path: { identity: text(account.id) } },
              body: { kind: text(stream.kind) as components["schemas"]["CaptureRequest"]["kind"], since, until },
            }),
          )
        : result(
            api.PUT("/v3/settings/streams/{identity}", {
              params: { path: { identity: text(stream.id) } },
              body: {
                version: Number(stream.version),
                enabled,
                interval_minutes: Number(interval),
              },
            }),
          );
    },
    onSuccess: async () => {
      toast.success(selection?.capture ? t.queued : t.saved);
      setSelection(undefined);
      await client.invalidateQueries({ queryKey: ["platform", "settings"] });
      await client.invalidateQueries({ queryKey: adminKey });
    },
  });
  return (
    <>
      <Card
        className="p18-card p18-stream-accounts"
        title={t.streams}
        aside={canRetry(query.error) &&
          <Button type="button" onClick={() => void query.refetch()}>
            {t.refresh}
          </Button>
        }
      >
        <State query={query} />
        {!!requestLimits.length && <details>
          <summary>{limitsCopy.syncLimits}</summary>
          <p>{limitsCopy.syncLimitsHint}</p>
          {Object.entries(t.providers).map(([provider, label]) => <details key={provider}>
            <summary>{label}</summary>
            <ul>{requestLimits.filter(row => row.provider === provider).map(row => (
              <li key={text(row.kind)}>
                {t.kinds[text(row.kind) as keyof typeof t.kinds] ?? text(row.kind)} · {Number(row.seconds).toLocaleString("ru-RU")}{"\u00a0"}{limitsCopy.seconds}
              </li>
            ))}</ul>
          </details>)}
        </details>}
        {query.data &&
          (rows(query.data.accounts).length ? (
            rows(query.data.accounts).map((account) => {
              const provider = t.providers[text(account.provider) as keyof typeof t.providers];
              const name = text(account.label, "").replace(new RegExp(`^${provider}\\s*[·:]\\s*`, "i"), "");
              return (
              <section className="p18-stream-account" key={text(account.id)}>
                <h3>{[provider, name].filter(Boolean).join(" · ")}</h3>
                <Table
                  wide
                  label={`${t.streams} ${text(account.label)}`}
                  headings={[
                    t.name,
                    t.status,
                    t.interval,
                    t.lastSuccess,
                    t.nextRun,
                    t.streamDetails,
                    t.actions,
                  ]}
                >
                  {rows(account.streams).map((stream) => {
                    const connection = connections.get(text(stream.id));
                    return <tr key={text(stream.id)} ref={focus === stream.id ? focusTarget : undefined}
                      data-linked-stream={focus === stream.id || undefined} tabIndex={-1}>
                      <th scope="row">
                        {t.kinds[text(stream.kind) as keyof typeof t.kinds] ??
                          text(stream.kind)}
                      </th>
                      <td className="p18-stream-status">
                        <StreamState state={stream.state} stale={stream.stale} />
                        {connection?.connection_need && <RequestConnection stream={connection} owner={integrations?.connection_owner} me={me} />}
                      </td>
                      <td className="numeric">
                        {text(stream.interval_minutes)}
                      </td>
                      <td>
                        <DateValue value={stream.last_success_at} time zone="Europe/Moscow" />
                      </td>
                      <td>
                        <DateValue
                          value={stream.next_attempt_at}
                          time
                          zone="Europe/Moscow"
                        />
                      </td>
                      <td>
                        {!!stream.error && <div>{text(stream.error)}</div>}
                        {text(stream.reason, "—")}
                      </td>
                      <td>
                        <div className="p18-actions">
                          {me.permissions.includes("integrations.write") && !!stream.supported && (
                            <Button
                              type="button"
                              onClick={() => {
                                mutation.reset();
                                setEnabled(!!stream.enabled);
                                setInterval(text(stream.interval_minutes));
                                setSelection({
                                  stream,
                                  account,
                                  capture: false,
                                });
                              }}
                            >
                              {t.configure}
                            </Button>
                          )}
                          {me.permissions.includes(
                            "marketplace_reports.sync",
                          ) && (
                            <Button
                              type="button"
                              disabled={
                                !stream.supported || !(stream.configured ?? account.configured) ||
                                  (!stream.enabled && stream.kind === "search_queries")
                              }
                              onClick={() => {
                                mutation.reset();
                                const end = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Moscow" });
                                const day = new Date(`${end}T00:00:00Z`);
                                const span = stream.kind === "funnel_days" ? 7 : stream.kind === "payments" ? 30 : 1;
                                if (stream.kind === "funnel_days") day.setUTCDate(day.getUTCDate() - 1);
                                setUntil(day.toISOString().slice(0, 10));
                                day.setUTCDate(day.getUTCDate() - span + 1);
                                setSince(day.toISOString().slice(0, 10));
                                setSelection({
                                  stream,
                                  account,
                                  capture: true,
                                });
                              }}
                            >
                              {stream.state === "unchecked" ? t.checkCapture : t.capture}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>;
                  })}
                </Table>
              </section>
            ); })
          ) : (
            <EmptyState title={t.empty} reason={t.noRows} />
          ))}
      </Card>
      {!!rows(query.data?.jobs).length && (
        <Card className="p18-card" title={t.jobs} aside={
          <ExplainValue request={countRequest("synchronizations", { view: "runs", recent: true })}>
            {rows(query.data?.jobs).length}
          </ExplainValue>
        }>
          <AttentionFilter {...jobs.controls} />
          <Table label={t.jobs} headings={[t.name, t.since, t.until, t.status]}>
            {jobs.rows.map((job) => (
              <tr key={text(job.id)}>
                <th scope="row">
                  {t.kinds[text(job.kind) as keyof typeof t.kinds] ??
                    text(job.kind)}
                </th>
                <td>
                  <DateValue value={job.since} />
                </td>
                <td>
                  <DateValue value={job.until} />
                </td>
                <td>
                  <span className="explain-inline">
                    <ExplainValue request={countRequest("synchronizations", { view: "runs", record_id: job.id })}>
                      <Status value={job.status} />
                    </ExplainValue>
                    <AttentionLabel signal={attentionOf(job.attention)} compact />
                  </span>
                </td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      <LocalStreams me={me} />
      <Dialog
        open={!!selection}
        onOpenChange={(open) => {
          if (!open && !mutation.isPending) setSelection(undefined);
        }}
        title={selection?.capture ? (selection.stream.state === "unchecked" ? t.checkCapture : t.capture) : t.configure}
        description={selection?.capture ? t.captureHint : t.streamHint}
      >
        <form
          className="p18-form"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <FormSection>
            {selection?.capture ? (
              <>
                <PeriodPicker
                  mode="date"
                  label={t.since}
                  value={since}
                  onChange={setSince}
                  required
                />
                <PeriodPicker
                  mode="date"
                  label={t.until}
                  value={until}
                  onChange={setUntil}
                  min={since}
                  required
                />
              </>
            ) : (
              <>
                <Switch
                  label={t.enabled}
                  checked={enabled}
                  onChange={setEnabled}
                />
                <Input
                  label={t.interval}
                  type="number"
                  min={30}
                  max={10080}
                  value={interval}
                  onChange={(e) => setInterval(e.target.value)}
                  required
                />
              </>
            )}
            <Failure error={mutation.error} />
            <Button
              type="submit"
              variant="primary"
              disabled={mutation.isPending}
            >
              {selection?.capture ? t.capture : t.save}
            </Button>
          </FormSection>
        </form>
      </Dialog>
    </>
  );
}
