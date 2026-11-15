import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  JobProgress,
  Select,
  Switch,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { response, State, useAction } from "../tables/shared";
import { r } from "./copy";
import { reportKey, canEdit, type Document } from "./model";
type Summary = components["schemas"]["SummaryResult"];
type Schedule = components["schemas"]["apps__api__report_schemas__Schedule"];
export default function Automation({
  document,
  me,
  dirty,
}: {
  document: Document;
  me: Me;
  dirty: boolean;
}) {
  const [initial, setInitial] = useState<Summary | null>(null),
    [schedule, setSchedule] = useState(false);
  const action = useAction(reportKey);
  const job = useQuery({
    queryKey: [...reportKey, document.id, "summary", initial?.id],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}/summary/{job_id}", {
          params: { path: { identity: document.id, job_id: initial!.id } },
        }),
      ),
    enabled: !!initial,
    initialData: initial ?? undefined,
    refetchInterval: (query) =>
      query.state.data &&
      ["queued", "running"].includes(query.state.data.status)
        ? 1500
        : false,
  });
  const summary = job.data;
  return (
    <Card title={r.summary}>
      <div className="stack">
        <p className="small muted">{r.summaryHint}</p>
        <div className="row-between">
          <Button
            disabled={
              dirty ||
              action.busy ||
              (!!summary && ["queued", "running"].includes(summary.status))
            }
            onClick={() =>
              void action.run(
                () =>
                  response(
                    api.POST("/v3/reports/{identity}/summary", {
                      params: { path: { identity: document.id } },
                      body: { request_key: crypto.randomUUID() },
                    }),
                  ),
                setInitial,
              )
            }
          >
            {r.requestSummary}
          </Button>
          {canEdit(document, me) &&
            me.roles.some((role) => ["head", "admin"].includes(role)) && (
              <Button onClick={() => setSchedule(true)}>{r.schedule}</Button>
            )}
        </div>
        {initial && <State query={job} />}
        {summary && (
          <>
            <JobProgress
              label={r.summary}
              value={summary.status === "done" ? 100 : 0}
              state={
                summary.status === "done"
                  ? "done"
                  : summary.status === "failed"
                    ? "error"
                    : summary.status === "running"
                      ? "running"
                      : "queued"
              }
            />
            {summary.error && <p role="alert">{summary.error}</p>}
            {summary.result && (
              <div className="p89-summary">
                {Object.entries(summary.result).map(([key, value]) => (
                  <div key={key}>
                    {typeof value === "string" ? (
                      <p>{value}</p>
                    ) : Array.isArray(value) ? (
                      <ul>
                        {value
                          .filter(
                            (item): item is string => typeof item === "string",
                          )
                          .map((item, i) => (
                            <li key={i}>{item}</li>
                          ))}
                      </ul>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </>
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
