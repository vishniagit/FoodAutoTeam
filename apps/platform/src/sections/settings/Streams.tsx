import { AttentionLabel } from "../../explain/AttentionLabel";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { attentionOf } from "../../explain/model";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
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
import { canRetry } from "../../ui/RequestState";
import "./p18.css";

export default function Streams({ me }: { me: Me }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...adminKey, "streams"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/streams", { signal })),
    staleTime: 60_000,
  });
  const accounts = rows(query.data?.accounts);
  const requestLimits = rows(query.data?.request_limits);
  const allStreams = accounts.flatMap((account) => rows(account.streams));
  const attention = useAttentionFilter(allStreams, (stream) => !!attentionOf(stream.attention));
  const jobs = useAttentionFilter(rows(query.data?.jobs), (job) => !!attentionOf(job.attention));
  const markedIds = new Set(attention.rows.map((stream) => stream.id));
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
              body: { kind: text(stream.kind) as "sales", since, until },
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
        <AttentionFilter {...attention.controls} />
        {query.data &&
          (rows(query.data.accounts).length ? (
            rows(query.data.accounts).map((account) => (
              <section className="p18-stream-account" key={text(account.id)}>
                <h3>
                  {
                    t.providers[
                      text(account.provider) as keyof typeof t.providers
                    ]
                  }{" "}
                  · {text(account.label)}
                </h3>
                <Table
                  label={`${t.streams} ${text(account.label)}`}
                  headings={[
                    t.name,
                    t.status,
                    t.interval,
                    t.lastSuccess,
                    t.nextRun,
                    t.error,
                    t.actions,
                  ]}
                >
                  {rows(account.streams).filter((stream) => markedIds.has(stream.id)).map((stream) => (
                    <tr key={text(stream.id)}>
                      <th scope="row">
                        {t.kinds[text(stream.kind) as keyof typeof t.kinds] ??
                          text(stream.kind)}
                      </th>
                      <td>
                        <span className="explain-inline">
                          <ExplainValue request={countRequest("synchronizations", { view: "runs", provider: account.provider,
                            account: account.id, stream: stream.kind })}>
                            {stream.enabled ? t.enabled : t.disabled}
                          </ExplainValue>
                          <AttentionLabel signal={attentionOf(stream.attention)} compact />
                        </span>
                      </td>
                      <td className="numeric">
                        {text(stream.interval_minutes)}
                      </td>
                      <td>
                        <DateValue value={stream.last_success_at} time />
                      </td>
                      <td>
                        <DateValue
                          value={stream.next_request_at ?? stream.next_run_at}
                          time
                        />
                      </td>
                      <td>{text(stream.error ?? stream.limitation, "—")}</td>
                      <td>
                        <div className="p18-actions">
                          {me.permissions.includes("integrations.write") && (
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
                                !stream.supported || !(stream.configured ?? account.configured)
                              }
                              onClick={() => {
                                mutation.reset();
                                setSelection({
                                  stream,
                                  account,
                                  capture: true,
                                });
                              }}
                            >
                              {t.capture}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </Table>
              </section>
            ))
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
        title={selection?.capture ? t.capture : t.configure}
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
