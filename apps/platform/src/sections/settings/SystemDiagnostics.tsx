import { FieldHelp } from "../../help/FieldHelp";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Input, Kpi } from "../../ui/primitives";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  Value,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { adminKey } from "./p18-model";
import { t } from "./p18-copy";
import "./p18.css";

export default function SystemDiagnostics({ me }: { me: Me }) {
  const query = useQuery({
    queryKey: [...adminKey, "queues"],
    queryFn: () => result(api.GET("/v3/settings/queues")),
    refetchInterval: 30_000,
  });
  const metrics = useQuery({
    queryKey: [...adminKey, "metrics"],
    queryFn: () => result(api.GET("/v3/settings/request-metrics")),
    refetchInterval: 30_000,
  });
  const client = useQueryClient();
  const [retry, setRetry] = useState<Row>(),
    [reason, setReason] = useState("");
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const requeue = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/settings/queues/{identity}/requeue", {
          params: { path: { identity: text(retry?.id) } },
          body: {
            version: Number(retry?.version),
            reason,
            idempotency_key: requestKey,
          },
        }),
      ),
    onSuccess: async () => {
      setRetry(undefined);
      await client.invalidateQueries({ queryKey: adminKey });
    },
  });
  const worker = record(query.data?.worker),
    outbox = record(query.data?.outbox);
  return (
    <>
      <Card
        className="p18-card"
        title={t.queues}
        aside={
          <Button type="button" onClick={() => void query.refetch()}>
            {t.refresh}
          </Button>
        }
      >
        <State query={query} />
        {query.data && (
          <>
            <Status value={worker.status} />
            <div className="p18-grid">
              {(["pending", "retry", "dead"] as const).map((key) => (
                <Kpi
                  key={key}
                  label={t[key]}
                  hint={key === "dead" && Number(outbox.dead) > 0 ? t.deadHint : undefined}
                  value={<Value value={outbox[key]} />}
                />
              ))}
            </div>
            <h3>{t.stages}</h3>
            <Table
              label={t.stages}
              headings={[t.name, t.status, t.lastSuccess, t.error]}
            >
              {rows(worker.stages).map((v) => (
                <tr key={text(v.stage)}>
                  <th scope="row">{text(v.label)}</th>
                  <td>
                    {v.status === "unknown" ? t.notRun : v.status === "warning" ? (
                      <span className="field-label-with-help"><Status value={v.status} /><FieldHelp title={t.checkStage} text={t.checkStageHint} /></span>
                    ) : <Status value={v.status} />}
                  </td>
                  <td>
                    <DateValue value={v.finished_at} time zone="Europe/Moscow" />
                  </td>
                  <td>{text(v.error_code, "—")}</td>
                </tr>
              ))}
            </Table>
            <h3>{t.cycles}</h3>
            <Table
              label={t.cycles}
              headings={[t.lastSuccess, t.status, t.error]}
            >
              {rows(worker.cycles).map((v) => (
                <tr key={text(v.id)}>
                  <th scope="row">
                    <DateValue value={v.started_at} time zone="Europe/Moscow" />
                  </th>
                  <td>
                    {v.status === "unknown" ? t.notRun : v.status === "warning" ? (
                      <span className="field-label-with-help"><Status value={v.status} /><FieldHelp title={t.checkStage} text={t.checkStageHint} /></span>
                    ) : <Status value={v.status} />}
                  </td>
                  <td>{text(v.error_code, "—")}</td>
                </tr>
              ))}
            </Table>
            <h3>{t.dead}</h3>
            <Table
              label={t.dead}
              headings={[t.name, t.count, t.error, t.actions]}
            >
              {rows(outbox.dead_letters).map((v) => (
                <tr key={text(v.id)}>
                  <th scope="row">{text(v.event_type)}</th>
                  <td className="numeric">{text(v.total_attempts)}</td>
                  <td>{text(v.error_code)}</td>
                  <td>
                    {me.permissions.includes("automation.write") && (
                      <Button
                        type="button"
                        onClick={() => {
                          requeue.reset();
                          setReason("");
                          setRequestKey(crypto.randomUUID());
                          setRetry(v);
                        }}
                      >
                        {t.requeue}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            {me.permissions.includes("automation.write") && (
              <QueueForm
                key={text(record(query.data.settings).version)}
                initial={record(query.data.settings)}
                done={() => void query.refetch()}
              />
            )}
          </>
        )}
      </Card>
      <Card className="p18-card" title={t.requestsMetrics}>
        <State query={metrics} />
        <p className="muted">{t.metricsHint}</p>
        {metrics.data && (
          <>
            <div className="p18-grid">
              <Kpi label={t.count} value={metrics.data.recorded_requests} />
              <Kpi label={t.error} value={metrics.data.errors} />
              <Kpi
                label={t.latency}
                value={<Value value={metrics.data.latency_mean_ms} />}
              />
            </div>
            <Table
              label={t.requestsMetrics}
              headings={[t.name, t.status, t.count, t.latency]}
            >
              {metrics.data.series.map((v) => (
                <tr key={`${v.method}-${v.route_template}-${v.status_class}`}>
                  <th scope="row">
                    {v.method} {v.route_template}
                  </th>
                  <td>{v.status_class}</td>
                  <td className="numeric">{v.count}</td>
                  <td className="numeric">
                    <Value value={v.latency_mean_ms} />
                  </td>
                </tr>
              ))}
            </Table>
          </>
        )}
      </Card>
      <Dialog
        description={t.reason}
        open={!!retry}
        onOpenChange={(open) => {
          if (!open && !requeue.isPending) setRetry(undefined);
        }}
        title={t.requeue}
      >
        <form
          className="p18-form"
          onSubmit={(e) => {
            e.preventDefault();
            requeue.mutate();
          }}
        >
          <FormSection>
            <Input
              label={t.reason}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              minLength={3}
              maxLength={1000}
            />
            <Failure error={requeue.error} />
            <Button type="submit" disabled={requeue.isPending}>
              {t.requeue}
            </Button>
          </FormSection>
        </form>
      </Dialog>
    </>
  );
}
function QueueForm({ initial, done }: { initial: Row; done: () => void }) {
  const [values, setValues] = useState(initial);
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/queues", {
          body: {
            version: Number(initial.version),
            batch_size: Number(values.batch_size),
            max_attempts: Number(values.max_attempts),
            max_requeues: Number(values.max_requeues),
            retry_seconds: Number(values.retry_seconds),
            retry_cap_seconds: Number(values.retry_cap_seconds),
            heartbeat_stale_seconds: Number(values.heartbeat_stale_seconds),
          },
        }),
      ),
    onSuccess: done,
  });
  return (
    <details>
      <summary>{t.queueSettings}</summary>
      <form
        className="p18-form"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <FormSection>
          {Object.entries(t.queueFields).map(([key, label]) => (
            <Input
              key={key}
              label={label}
              type="number"
              value={text(values[key])}
              onChange={(e) => setValues({ ...values, [key]: e.target.value })}
              required
              min={key === "max_requeues" ? 0 : 1}
            />
          ))}
          <Failure error={mutation.error} />
          <Button type="submit" disabled={mutation.isPending}>
            {t.save}
          </Button>
        </FormSection>
      </form>
    </details>
  );
}
