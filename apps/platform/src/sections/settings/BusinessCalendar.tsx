import { p12 } from "../../i18n/p12";
import { FormSection } from "../../ui/primitives";
import { f3 } from "../autopilot/f3-copy";
import { ToolSelect as Select } from "../tasks/ToolSelect";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { Button, Card, Checkbox, Input } from "../../ui/primitives";
import { DateValue, Failure, State } from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { tt as t } from "../tasks/tools-copy";
import "../tasks/task-tools.css";
const key = ["platform", "business-calendar"];
const clock = (n: number) =>
  `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
const minute = (s: string) => s.split(":").reduce((total, value) => total * 60 + Number(value), 0);
const load = () => result(api.GET("/v3/settings/calendar"));
type Calendar = Awaited<ReturnType<typeof load>>;
export default function BusinessCalendar() {
  const query = useQuery({ queryKey: key, queryFn: load });
  return (
    <Card title={p12.settingsTabs.calendar}>
      <State query={query} />
      {query.data?.version === 0 && <p role="status">{f3.calendar}</p>}
      {query.data && <Form key={query.data.version} initial={query.data} />}
    </Card>
  );
}
function Form({ initial }: { initial: Calendar }) {
  const client = useQueryClient();
  const preset = useQuery({
    queryKey: ["platform", "calendar-preset"],
    queryFn: () => result(api.GET("/v3/settings/calendar/preset")),
  });
  const { can_edit: canEdit, ...values } = initial;
  const [body, setBody] = useState(values),
    [startTime, setStartTime] = useState(clock(values.start_minute ?? 540)),
    [endTime, setEndTime] = useState(clock(values.end_minute ?? 1080)),
    [day, setDay] = useState(""),
    [working, setWorking] = useState(false),
    [reason, setReason] = useState(""),
    [start, setStart] = useState(""),
    [minutes, setMinutes] = useState(480);
  const save = useMutation({
    mutationFn: () => result(api.PUT("/v3/settings/calendar", { body: { ...body, start_minute: minute(startTime), end_minute: minute(endTime) } })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
    },
  });
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/settings/calendar/preview", {
          body: { start_at: `${start}T06:00:00Z`, work_minutes: minutes },
        }),
      ),
  });
  return (
    <div className="stack p16-form">
      <p className="muted">{t.calendarHint}</p>
      {canEdit && preset.data && (
        <div className="stack">
          <Button className="calendar-preset-button" type="button" onClick={() => {
            const overrides = new Map((preset.data?.overrides ?? []).map((item) => [item.date, item]));
            for (const item of body.overrides ?? []) overrides.set(item.date, item);
            setBody({ ...body, overrides: [...overrides.values()].sort((a, b) => a.date.localeCompare(b.date)) });
          }}>{f3.calendarPreset}</Button>
          <p className="muted">{f3.calendarPresetHint}</p>
        </div>
      )}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <FormSection>
          <fieldset
            className="stack p16-fieldset"
            disabled={!canEdit || save.isPending}
          >
            <legend>{t.workweek}</legend>
            <div className="row p16-wrap">
              {t.weekdays.map((label, i) => (
                <label className="inline" key={label}>
                  <Checkbox
                    label={label}
                    checked={body.workweek?.includes(i) ?? false}
                    onChange={(checked) =>
                      setBody({
                        ...body,
                        workweek: checked
                          ? [...(body.workweek ?? []), i]
                          : (body.workweek ?? []).filter((v) => v !== i),
                      })
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
            <Select
              label={t.timezone}
              value={body.timezone ?? "Europe/Moscow"}
              onChange={(v) =>
                setBody({
                  ...body,
                  timezone:
                    v as components["schemas"]["CalendarSettings"]["timezone"],
                })
              }
              options={[
                { value: "Europe/Moscow", label: f3.moscow },
                { value: "UTC", label: f3.utc },
              ]}
            />
            <Input
              label={t.startTime}
              type="text"
              inputMode="text"
              pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
              placeholder="09:00"
              hint={f3.calendarTimeHint}
              required
              value={startTime}
              onChange={(e) => setStartTime(e.target.value)}
            />
            <Input
              label={t.endTime}
              type="text"
              inputMode="text"
              pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
              placeholder="09:00"
              hint={f3.calendarTimeHint}
              required
              value={endTime}
              onChange={(e) => setEndTime(e.target.value)}
            />
            <details>
              <summary>
                {t.overrides} · {body.overrides?.length ?? 0}
              </summary>
              <ul>
                {body.overrides?.map((r, i) => (
                  <li key={r.date}>
                    <DateValue value={r.date} /> ·{" "}
                    {r.working ? t.working : t.disabled} · {r.reason}{" "}
                    <Button
                      type="button"
                      onClick={() =>
                        setBody({
                          ...body,
                          overrides: body.overrides?.filter(
                            (_, index) => index !== i,
                          ),
                        })
                      }
                    >
                      {t.remove}
                    </Button>
                  </li>
                ))}
              </ul>
            </details>
            <PeriodPicker
              mode="date"
              label={t.date}
              value={day}
              onChange={setDay}
            />
            <label className="inline">
              <Checkbox
                label={t.working}
                checked={working}
                onChange={setWorking}
              />
              {t.working}
            </label>
            <Input
              label={t.reason}
              value={reason}
              maxLength={500}
              onChange={(e) => setReason(e.target.value)}
            />
            <Button
              type="button"
              disabled={
                !day ||
                !reason.trim() ||
                !!body.overrides?.some((r) => r.date === day)
              }
              onClick={() => {
                setBody({
                  ...body,
                  overrides: [
                    ...(body.overrides ?? []),
                    { date: day, working, reason },
                  ],
                });
                setDay("");
                setReason("");
              }}
            >
              {t.addDay}
            </Button>
          </fieldset>
          <Failure error={save.error} />
          {canEdit && (
            <Button type="submit" disabled={save.isPending}>
              {t.save}
            </Button>
          )}
        </FormSection>
      </form>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          preview.mutate();
        }}
      >
        <FormSection>
          <h3>{t.deadlinePreview}</h3>
          <PeriodPicker
            mode="date"
            label={t.date}
            value={start}
            onChange={setStart}
            required
          />
          <Input
            label={t.duration}
            type="number"
            value={minutes}
            min={1}
            max={100000}
            onChange={(e) => setMinutes(Number(e.target.value))}
          />
          <Failure error={preview.error} />
          <Button type="submit" disabled={!start || preview.isPending}>
            {t.deadlinePreview}
          </Button>
          {preview.data && (
            <p aria-live="polite">
              {t.deadline}: <DateValue value={preview.data.due_at} time />
            </p>
          )}
        </FormSection>
      </form>
    </div>
  );
}
