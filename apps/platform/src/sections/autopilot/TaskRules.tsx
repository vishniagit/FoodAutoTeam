import { t as autopilot } from "./copy";
import { f3 } from "./f3-copy";
import { ToolSelect as Select } from "../tasks/ToolSelect";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, EmptyState, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DateValue, Failure, State, record } from "../../ui/Operations";
import { TableRows } from "../../ui/TableRows";
import { tt as t } from "../tasks/tools-copy";
import "../tasks/task-tools.css";
const key = ["platform", "task-rules"];
const load = () => result(api.GET("/v3/autopilot/task-rules"));
type Data = Awaited<ReturnType<typeof load>>;
type Rule = Data["items"][number];
export default function TaskRules() {
  const query = useQuery({ queryKey: key, queryFn: load, staleTime: 60_000 });
  const calendar = useQuery({
    queryKey: ["platform", "calendar"],
    queryFn: () => result(api.GET("/v3/settings/calendar")),
    staleTime: 60_000,
  });
  const client = useQueryClient();
  const run = useMutation({
    mutationFn: (code: string) =>
      result(
        api.POST("/v3/autopilot/task-rules/{code}/run", {
          params: { path: { code } },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["platform", "tasks"] });
    },
  });
  const [editing, setEditing] = useState<Rule | null>(null);
  const [history, setHistory] = useState<string | null>(null);
  const headings = [t.name, t.role, f3.workdays, f3.open, f3.overdue, f3.unassigned, t.created, t.checked];
  if (query.data?.can_configure) headings.push(t.actions);
  return (
    <Card title={autopilot.taskRules} className="p16-rules">
      <State query={query} />
      <Failure error={run.error} />
      {calendar.data?.version === 0 && <p role="status">{f3.calendar}</p>}
      {query.data && (
        <TableRows
          tableId="autopilot.task-rules"
          caption={autopilot.taskRules}
          headings={headings}
          columnKinds={["longtext", "text", "number", "number", "number", "number", "number", "date", "actions"]}
          defaultVisible={headings.map((_, index) => index)}
        >
          {query.data.items.map((r) => (
            <tr key={r.code}>
              <th scope="row">
                {r.name}
                <small>{t.modes[r.mode]}</small>
                {r.hints.filter(hint => hint !== "off").map((hint) => (
                  <small key={hint}>
                    {f3.hints[hint as keyof typeof f3.hints]}
                  </small>
                ))}
                {r.mass > 0 && (
                  <small>
                    {f3.hints.burst}: {r.mass}
                  </small>
                )}
              </th>
              <td>
                {query.data?.people.find(
                  (person) => person.value === r.assignee_id,
                )?.label ?? r.role_name}
                {r.assignee_id && <small>{r.role_name}</small>}
              </td>
              <td>{r.days}</td>
              <td>{r.open}</td>
              <td>{r.overdue}</td>
              <td>{r.unassigned}</td>
              <td>{r.created}</td>
              <td>
                <DateValue value={r.last_run_at} time zone="Europe/Moscow" />
              </td>
              {query.data.can_configure && (
                <td>
                  <div className="row p16-wrap">
                    <span title={r.mode === "disabled" ? f3.enableToRun : !r.version ? f3.saveToRun : undefined}>
                    <Button
                      disabled={
                        run.isPending || !r.version || r.mode === "disabled"
                      }
                      onClick={() => run.mutate(r.code)}
                    >
                      {f3.run}
                    </Button>
                    </span>
                    <Button onClick={() => setEditing(r)}>{t.edit}</Button>
                    <Button onClick={() => setHistory(r.code)}>
                      {t.history}
                    </Button>
                  </div>
                </td>
              )}
            </tr>
          ))}
        </TableRows>
      )}
      <Dialog
        description={t.actions}
        open={!!editing}
        onOpenChange={(v) => {
          if (!v) setEditing(null);
        }}
        title={t.config}
      >
        {editing && query.data && (
          <Editor
            key={`${editing.code}:${editing.version}`}
            rule={editing}
            people={query.data.people}
            close={() => setEditing(null)}
          />
        )}
      </Dialog>
      <Dialog
        description={t.actions}
        open={!!history}
        onOpenChange={(v) => {
          if (!v) setHistory(null);
        }}
        title={t.history}
      >
        {history && (
          <History code={history} people={query.data?.people ?? []} />
        )}
      </Dialog>
    </Card>
  );
}
function Editor({
  rule,
  people,
  close,
}: {
  rule: Rule;
  people: Data["people"];
  close: () => void;
}) {
  const client = useQueryClient();
  const [mode, setMode] = useState(rule.mode),
    [config, setConfig] = useState(rule.config),
    [assignee, setAssignee] = useState(rule.assignee_id ?? "");
  const body = {
    code: rule.code as components["schemas"]["SignalTaskRuleWrite"]["code"],
    version: rule.version,
    mode,
    config,
    assignee_id: assignee || null,
  };
  const [ack, setAck] = useState(false);
  const save = useMutation({
    mutationFn: () => result(api.PUT("/v3/autopilot/task-rules", { body })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      close();
    },
  });
  const trial = useMutation({
    mutationFn: async () => ({
      ...(await result(api.POST("/v3/autopilot/task-rules/trial", { body }))),
      input: JSON.stringify(body),
    }),
  });
  const matchingTrial = trial.data?.input === JSON.stringify(body);
  return (
    <form
      className="stack p16-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!matchingTrial && !ack) {
          setAck(true);
          return;
        }
        save.mutate();
      }}
    >
      <p>
        {rule.name}
      </p>
      <Select
        label={t.mode}
        value={mode}
        options={Object.entries(t.modes).map(([value, label]) => ({
          value,
          label,
        }))}
        onChange={(v) => {
          setMode(v as Rule["mode"]);
          trial.reset();
          setAck(false);
        }}
      />
      {Object.entries(config).map(([name, value]) => (
        <Input
          key={name}
          label={t.thresholds[name] ?? name}
          type="number"
          required
          value={value}
          onChange={(e) => {
            setConfig({ ...config, [name]: Number(e.target.value) });
            trial.reset();
            setAck(false);
          }}
        />
      ))}
      <Select
        label={t.executor}
        value={assignee || "auto"}
        onChange={(v) => {
          setAssignee(v === "auto" ? "" : v);
          trial.reset();
          setAck(false);
        }}
        options={[
          { value: "auto", label: t.auto },
          ...people
            .filter((p) => p.roles.includes(rule.role))
            .map((p) => ({ value: p.value, label: p.label })),
        ]}
      />
      <p className="muted">{t.trialHint}</p>
      {!matchingTrial && <p role="status">{f3.trialWarning}</p>}
      <Failure error={save.error || trial.error} />
      <div className="row p16-wrap">
        <Button
          type="submit"
          variant="primary"
          disabled={save.isPending || trial.isPending}
        >
          {ack && !matchingTrial ? f3.saveAnyway : t.save}
        </Button>
        <Button
          type="button"
          disabled={trial.isPending || save.isPending}
          onClick={() => trial.mutate()}
        >
          {t.trial}
        </Button>
      </div>
      {trial.data && matchingTrial && (
        <section aria-label={t.preview} aria-live="polite">
          <h3>{t.preview}</h3>
          <p>
            {t.signals}: {trial.data.signals} · {t.held}: {trial.data.held}
          </p>
          {trial.data.projected && <p>{f3.observe}</p>}
          {trial.data.changes.length ? (
            <ul>
              {trial.data.changes.map((change, i) => (
                <li key={i}>
                  {f3.trialActions[change.action]}: {change.title}
                </li>
              ))}
            </ul>
          ) : (
            <p>{f3.noEffects}</p>
          )}
        </section>
      )}
    </form>
  );
}
function History({ code, people }: { code: string; people: Data["people"] }) {
  const query = useQuery({
    queryKey: [...key, "history", code],
    queryFn: () =>
      result(
        api.GET("/v3/autopilot/task-rules/{code}/history", {
          params: { path: { code } },
        }),
      ),
  });
  return (
    <>
      <State query={query} />
      {query.data?.items.length ? (
        <ul>
          {query.data.items.map((r) => (
            <li key={r.id}>
              <DateValue value={r.at} time zone="Europe/Moscow" /> · {r.actor}
              <p>{t.modes[String(r.detail.mode)] ?? t.empty}</p>
              <p>
                {t.executor}:{" "}
                {r.detail.assignee_id
                  ? (people.find(
                      (person) => person.value === r.detail.assignee_id,
                    )?.label ?? t.empty)
                  : t.auto}
              </p>
              <ul>
                {Object.entries(record(r.detail.config)).map(
                  ([name, value]) => (
                    <li key={name}>
                      {t.thresholds[name] ?? name}: {String(value)}
                    </li>
                  ),
                )}
              </ul>
            </li>
          ))}
        </ul>
      ) : (
        query.data && <EmptyState title={t.history} reason={t.noMatches} />
      )}
    </>
  );
}
