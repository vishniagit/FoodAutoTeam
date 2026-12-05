import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { effectiveRoles } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import Select from "./ReportSelect";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Switch,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { response, State, useAction } from "../tables/shared";
import { r } from "./copy";
import AIConfirmation from "./AIConfirmation";
import Deliveries from "./Deliveries";
import { periodLabel } from "../../ui/PeriodPicker";
import { reportKey, canEdit, type Document } from "./model";
type Schedule = components["schemas"]["apps__api__report_schemas__Schedule"];
export default function Automation({
  document,
  me,
  dirty,
  scheduleSignal = 0,
}: {
  document: Document;
  me: Me;
  dirty: boolean;
  scheduleSignal?: number;
}) {
  const [schedule, setSchedule] = useState(false);
  useEffect(() => {
    if (scheduleSignal > 0) setSchedule(true);
  }, [scheduleSignal]);
  const [estimate, setEstimate] = useState<
    components["schemas"]["AIEstimate"] | null
  >(null);
  const action = useAction(reportKey);
  const availability = useAIAvailability("report_summary", r.summary);
  const history = useQuery({
    queryKey: [...reportKey, document.id, "summaries"],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}/summaries", {
          params: { path: { identity: document.id } },
        }),
      ),
    refetchInterval: (q) =>
      q.state.data?.items.some((item) =>
        ["queued", "running"].includes(item.job.status),
      )
        ? 1500
        : false,
  });
  const summary = history.data?.items[0]?.job;
  return (
    <Card title={r.summary}>
      <div className="stack">
        <p className="small muted">{r.summaryHint}</p>
        <div className="row-between">
          <Button
            busy={action.busy || (!!summary && ["queued", "running"].includes(summary.status))}
            disabled={
              dirty || !availability.available ||
              action.busy ||
              (!!summary && ["queued", "running"].includes(summary.status))
            }
            onClick={() =>
              void action.run(
                () =>
                  response(
                    api.GET("/v3/reports/{identity}/summary-estimate", {
                      params: { path: { identity: document.id } },
                    }),
                  ),
                setEstimate,
              )
            }
          >
            {r.requestSummary}
          </Button>
          {canEdit(document, me) &&
            effectiveRoles(me).some((role) => ["head", "admin"].includes(role)) && (
              <Button onClick={() => setSchedule(true)}>{r.schedule}</Button>
            )}
        </div>
        <AIAvailabilityNotice availability={availability} />
        <State query={history} />
        {action.error && <p role="alert">{action.error}</p>}
        {estimate && (
          <AIConfirmation
            estimate={{ ...estimate, ready: estimate.ready && availability.available }}
            help={<AIAvailabilityNotice availability={availability} />}
            title={r.confirmSummary}
            close={() => setEstimate(null)}
            busy={action.busy}
            error={action.error}
            confirm={() =>
              void action.run(
                () =>
                  response(
                    api.POST("/v3/reports/{identity}/summary", {
                      params: { path: { identity: document.id } },
                      body: { request_key: crypto.randomUUID() },
                    }),
                  ),
                () => setEstimate(null),
              )
            }
          />
        )}
        {summary && (
          <>
            <AiProgress
              phase={aiPhase(summary.status) ?? "queued"}
              compact={summary.status === "done"}
              since={summary.created_at}
              label={summary.status === "running" ? `${r.summary}: ${u22.ai.running}` : undefined}
              error={summary.error}
              expected={u22.ai.typical}
            />
            {history.data?.items[0] && (
              <SummaryView item={history.data.items[0]} />
            )}
          </>
        )}
        {(history.data?.items.length ?? 0) > 1 && (
          <details>
            <summary>{r.history}</summary>
            {history.data!.items.slice(1).map((item) => (
              <SummaryView key={item.job.id} item={item} />
            ))}
          </details>
        )}
        {canEdit(document, me) &&
          effectiveRoles(me).some((role) => ["head", "admin"].includes(role)) && (
            <Deliveries id={document.id} dirty={dirty} />
          )}
        {schedule && (
          <ScheduleEditor
            document={document}
            close={() => setSchedule(false)}
          />
        )}
      </div>
    </Card>
  );
}
function SummaryView({
  item,
}: {
  item: components["schemas"]["SummaryHistoryItem"];
}) {
  const result = item.job.result;
  return (
    <article className="p89-summary">
      <p className="small muted">
        {r.version} {item.report_version} ·{" "}
        {item.period
          ? periodLabel(`${item.period.since}:${item.period.until}`)
          : "—"}{" "}
        ·{" "}
        {new Date(item.job.finished_at ?? item.job.created_at).toLocaleString(
          "ru-RU",
          { timeZone: "Europe/Moscow" },
        )}{" "}
        МСК{item.cost !== null && ` · ${item.cost} ₽`}
      </p>
      {result && (
        <>
          <h3>{r.main}</h3>
          <p>{typeof result.headline === "string" ? result.headline : "—"}</p>
          <h3>{r.points}</h3>
          <ul>
            {Array.isArray(result.points) &&
              result.points
                .filter((v): v is string => typeof v === "string")
                .map((v, i) => <li key={i}>{v}</li>)}
          </ul>
          <aside className="report-limitations">
            <h3>{r.limitations}</h3>
            <ul>
              {Array.isArray(result.limitations) &&
                result.limitations
                  .filter((v): v is string => typeof v === "string")
                  .map((v, i) => <li key={i}>{v}</li>)}
            </ul>
          </aside>
        </>
      )}
    </article>
  );
}
function ScheduleEditor({
  document,
  close,
}: {
  document: Document;
  close: () => void;
}) {
  const options = useQuery({
    queryKey: [...reportKey, "schedule-options"],
    queryFn: () => response(api.GET("/v3/reports/schedule-options")),
  });
  const schedule = useQuery({
    queryKey: [...reportKey, document.id, "schedule"],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}/schedule", {
          params: { path: { identity: document.id } },
        }),
      ),
  });
  return (
    <Dialog
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={r.schedule}
      description={r.time}
    >
      <State query={options} />
      <State query={schedule} />
      {options.data && schedule.data && (
        <ScheduleForm
          key={schedule.data.version}
          document={document}
          options={options.data}
          saved={schedule.data}
          close={close}
        />
      )}
    </Dialog>
  );
}
function ScheduleForm({
  document,
  options,
  saved,
  close,
}: {
  document: Document;
  options: components["schemas"]["ScheduleOptions"];
  saved: components["schemas"]["ScheduleResult"];
  close: () => void;
}) {
  const settings = saved.settings;
  const [value, setValue] = useState<Schedule>({
    version: saved.version,
    enabled: settings.enabled === true,
    frequency: settings.frequency === "weekly" ? "weekly" : "daily",
    weekday: typeof settings.weekday === "number" ? settings.weekday : 0,
    run_time:
      typeof settings.run_time === "string" ? settings.run_time : "09:00",
    targets: Array.isArray(settings.targets)
      ? settings.targets.filter((v): v is string => typeof v === "string")
      : [],
    period: ["fixed", "previous_day", "last_7_days", "previous_month"].includes(
      String(settings.period),
    )
      ? (settings.period as Schedule["period"])
      : "last_7_days",
  });
  const action = useAction(reportKey),
    update = (patch: Partial<Schedule>) =>
      setValue((v) => ({ ...v, ...patch }));
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void action.run(
          () =>
            response(
              api.PUT("/v3/reports/{identity}/schedule", {
                params: { path: { identity: document.id } },
                body: value,
              }),
            ),
          close,
        );
      }}
    >
      <Switch
        label={r.enabled}
        checked={value.enabled ?? false}
        onChange={(enabled) => update({ enabled })}
      />
      <Select
        label={r.frequency}
        value={value.frequency ?? "daily"}
        onChange={(frequency) =>
          update({ frequency: frequency as Schedule["frequency"] })
        }
        options={[
          { value: "daily", label: r.daily },
          { value: "weekly", label: r.weekly },
        ]}
      />
      {value.frequency === "weekly" && (
        <Select
          label={r.weekday}
          value={String(value.weekday)}
          onChange={(weekday) => update({ weekday: Number(weekday) })}
          options={r.weekdays.map((label, i) => ({ value: String(i), label }))}
        />
      )}
      <Input
        label={r.time}
        type="time"
        required
        value={value.run_time}
        onChange={(e) => update({ run_time: e.target.value })}
      />
      <Select
        label={r.schedulePeriod}
        value={value.period ?? "last_7_days"}
        onChange={(period) => update({ period: period as Schedule["period"] })}
        options={["fixed", "previous_day", "last_7_days", "previous_month"].map(
          (value) => ({
            value,
            label:
              r[
                value as
                  "fixed" | "previous_day" | "last_7_days" | "previous_month"
              ],
          }),
        )}
      />
      <fieldset className="p89-options">
        <legend>{r.targets}</legend>
        {options.destinations.map((target) => (
          <label className="p89-option" key={target.key}>
            <Checkbox
              label={target.label}
              checked={value.targets?.includes(target.key) ?? false}
              onChange={(checked) =>
                update({
                  targets: checked
                    ? [...(value.targets ?? []), target.key]
                    : value.targets?.filter((v) => v !== target.key),
                })
              }
            />
            {target.label}
          </label>
        ))}
      </fieldset>
      {!options.destinations.length && <p>{r.noTargets}</p>}
      {!options.ready && <p>{r.notReady}</p>}
      {saved.next_run_at && (
        <p>
          {r.nextRun}:{" "}
          {new Intl.DateTimeFormat("ru-RU", {
            dateStyle: "short",
            timeStyle: "short",
            timeZone: "Europe/Moscow",
          }).format(new Date(saved.next_run_at))}{" "}
          МСК
        </p>
      )}
      {action.error && <p role="alert">{action.error}</p>}
      <Button
        variant="primary"
        disabled={
          action.busy ||
          (!!value.enabled && (!options.ready || !value.targets?.length))
        }
      >
        {r.scheduleSave}
      </Button>
    </form>
  );
}
