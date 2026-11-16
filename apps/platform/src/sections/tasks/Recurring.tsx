import { f3 } from "../autopilot/f3-copy";
import { Checkbox } from "../../ui/primitives";
import { ToolSelect as Select } from "./ToolSelect";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { Button, Card, EmptyState, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DateValue, Failure, State, Table } from "../../ui/Operations";
import { tt as t } from "./tools-copy";
const key = ["platform", "task-schedules"];
const load = () => result(api.GET("/v3/tasks/tools/schedules"));
type Schedule = Awaited<ReturnType<typeof load>>["items"][number];
type Body = components["schemas"]["ScheduleInput"];
function bodyOf(s: Schedule): Body {
  return {
    title: s.title,
    role: s.role,
    priority: s.priority,
    every: s.every,
    weekday: s.weekday,
    monthday: s.monthday,
    due_days: s.due_days,
    move_to_workday: s.move_to_workday,
    active: s.active,
    steps: s.steps,
    sku_id: s.product?.id as string | undefined,
  };
}
export default function Recurring() {
  const client = useQueryClient(),
    query = useQuery({ queryKey: key, queryFn: load });
  const [pick, setPick] = useState<Schedule | "new" | null>(null);
  const pause = useMutation({
    mutationFn: (s: Schedule) =>
      result(
        api.PUT("/v3/tasks/tools/schedules/{identity}", {
          params: { path: { identity: s.id } },
          body: { ...bodyOf(s), version: s.version, active: !s.active },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
    },
  });
  return (
    <Card
      title={t.recurring}
      className="p16-table p16-recurring"
      aside={
        query.data?.can_write && (
          <Button onClick={() => setPick("new")}>{t.newSchedule}</Button>
        )
      }
    >
      <State query={query} />
      <Failure error={pause.error} />
      {query.data && !query.data.items.length && (
        <EmptyState title={t.recurring} reason={t.noMatches} />
      )}
      {query.data && !!query.data.items.length && (
        <Table
          label={t.recurring}
          headings={[t.name, t.role, t.frequency, t.next, t.actions]}
        >
          {query.data.items.map((r) => (
            <tr key={r.id}>
              <th scope="row">{r.title}</th>
              <td>{r.role_name}</td>
              <td>{r.described}</td>
              <td>{r.active ? <DateValue value={r.next_on} /> : t.paused}</td>
              <td>
                {query.data.can_write && (
                  <div className="row p16-wrap">
                    <Button onClick={() => setPick(r)}>{t.edit}</Button>
                    <Button
                      disabled={pause.isPending}
                      onClick={() => pause.mutate(r)}
                    >
                      {r.active ? t.pause : t.resume}
                    </Button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Dialog
        description={t.actions}
        open={!!pick}
        onOpenChange={(v) => {
          if (!v) setPick(null);
        }}
        title={t.scheduleTitle}
      >
        {pick && query.data && (
          <Form
            key={pick === "new" ? "new" : pick.id}
            item={pick === "new" ? null : pick}
            roles={query.data.roles}
            close={() => setPick(null)}
          />
        )}
      </Dialog>
    </Card>
  );
}
function Form({
  item,
  roles,
  close,
}: {
  item: Schedule | null;
  roles: Record<string, string>;
  close: () => void;
}) {
  const client = useQueryClient(),
    [body, setBody] = useState<Body>(
      item
        ? bodyOf(item)
        : {
            title: "",
            role: Object.keys(roles)[0] ?? "",
            every: "workday",
            move_to_workday: false,
            due_days: 1,
            steps: [],
            priority: "normal",
            active: true,
          },
    );
  const [steps, setSteps] = useState(item?.steps.join("\n") ?? "");
  const save = useMutation({
    mutationFn: () => {
      const value = {
        ...body,
        steps: steps.split("\n").filter((s) => s.trim()),
      };
      return item
        ? result(
            api.PUT("/v3/tasks/tools/schedules/{identity}", {
              params: { path: { identity: item.id } },
              body: { ...value, version: item.version },
            }),
          )
        : result(api.POST("/v3/tasks/tools/schedules", { body: value }));
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      close();
    },
  });
  return (
    <form
      className="stack p16-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Input
        label={t.name}
        required
        minLength={3}
        maxLength={200}
        value={body.title}
        onChange={(e) => setBody({ ...body, title: e.target.value })}
      />
      <Select
        label={t.role}
        value={body.role}
        onChange={(role) => setBody({ ...body, role })}
        options={Object.entries(roles).map(([value, label]) => ({
          value,
          label,
        }))}
      />
      <Select
        label={t.frequency}
        value={body.every}
        onChange={(every) =>
          setBody({
            ...body,
            every: every as Body["every"],
            weekday: 0,
            monthday: 1,
          })
        }
        options={Object.entries(t.frequencies).map(([value, label]) => ({
          value,
          label,
        }))}
      />
      {body.every === "week" && (
        <Select
          label={t.weekday}
          value={String(body.weekday ?? 0)}
          onChange={(v) => setBody({ ...body, weekday: Number(v) })}
          options={t.weekdays.map((label, i) => ({ value: String(i), label }))}
        />
      )}
      {body.every === "month" && (
        <Select
          label={t.monthday}
          value={
            body.monthday === 0 ? "0" : body.monthday === -1 ? "-1" : "day"
          }
          onChange={(v) =>
            setBody({ ...body, monthday: v === "day" ? 1 : Number(v) })
          }
          options={[
            { value: "0", label: f3.monthEnd },
            { value: "-1", label: f3.workingMonthEnd },
            { value: "day", label: f3.monthNumber },
          ]}
        />
      )}
      {body.every === "month" && (body.monthday ?? 1) > 0 && (
        <Input
          label={f3.monthNumber}
          type="number"
          min={1}
          max={31}
          required
          value={body.monthday ?? 1}
          onChange={(e) =>
            setBody({ ...body, monthday: Number(e.target.value) })
          }
        />
      )}
      {body.every !== "workday" && (
        <Checkbox
          label={f3.moveToWorkday}
          showLabel
          checked={body.move_to_workday ?? false}
          onChange={(v) => setBody({ ...body, move_to_workday: v })}
        />
      )}
      <Input
        label={f3.dueDays}
        type="number"
        min={0}
        max={30}
        value={body.due_days ?? 1}
        onChange={(e) => setBody({ ...body, due_days: Number(e.target.value) })}
      />
      <label>
        {t.steps}
        <textarea
          aria-label={t.steps}
          value={steps}
          onChange={(e) => setSteps(e.target.value)}
        />
      </label>
      <Failure error={save.error} />
      <Button
        type="submit"
        disabled={save.isPending || body.title.trim().length < 3}
      >
        {t.save}
      </Button>
    </form>
  );
}
