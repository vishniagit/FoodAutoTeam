import { FormSection } from "../../ui/primitives";
import { Textarea } from "../../ui/primitives";
import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, Input, Select, Switch } from "../../ui/primitives";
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
import { adminKey, parseObject } from "./p18-model";
import { t } from "./p18-copy";
import "./p18.css";
import { aiSettings as a } from "../../i18n/terms";
import { aiAvailabilityKey } from "../../ui/AIAvailability";
import type { components } from "../../api/schema";

type Task = components["schemas"]["TaskState"];
type Global = components["schemas"]["GlobalSettings"];

export function useAISettingsTasks() {
  return useQuery({
    queryKey: [...adminKey, "ai-tasks"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/ai/tasks", { signal })),
  });
}

function Changed({
  value,
}: {
  value: Pick<Global, "changed_at" | "changed_by">;
}) {
  return (
    <small className="muted">
      {value.changed_at ? (
        <>
          {a.changed} · {value.changed_by || a.actor} ·{" "}
          <DateValue value={value.changed_at} time zone="Europe/Moscow" />
        </>
      ) : (
        a.unchanged
      )}
    </small>
  );
}

export default function AIAdmin({
  editable = true,
  limits,
}: {
  editable?: boolean;
  limits?: ReactNode;
}) {
  const client = useQueryClient();
  const budgets = useQuery({
    queryKey: [...adminKey, "ai"],
    queryFn: () => result(api.GET("/v3/settings/ai/admin")),
    enabled: editable,
  });
  const tasks = useAISettingsTasks();
  const prompts = useQuery({
    queryKey: [...adminKey, "prompts"],
    queryFn: () => result(api.GET("/v3/settings/ai/prompts")),
    enabled: editable,
  });
  const [budget, setBudget] = useState<Row>(),
    [prompt, setPrompt] = useState<Row>();
  const [confirm, setConfirm] = useState<Global>();
  const global = tasks.data?.global;
  const taskList = tasks.data?.tasks ?? [];
  const taskLabels = new Map(taskList.map((task) => [task.code, task.label]));
  const canEdit = editable && tasks.data?.configurable;
  const refresh = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: adminKey }),
      client.invalidateQueries({ queryKey: aiAvailabilityKey }),
      client.invalidateQueries({
        queryKey: ["platform", "assistant", "status"],
      }),
      client.invalidateQueries({
        queryKey: ["platform", "insights", "estimate"],
      }),
      client.invalidateQueries({
        queryKey: ["platform", "new-products", "market"],
      }),
      client.invalidateQueries({ queryKey: ["supplier-research"] }),
      client.invalidateQueries({ queryKey: ["supplier-offers"] }),
    ]);
  };
  const toggleGlobal = useMutation({
    mutationFn: (previous: Global) =>
      result(
        api.PUT("/v3/settings/ai/global", {
          body: { enabled: !previous.enabled, version: previous.version },
        }),
      ),
    onSuccess: async () => {
      await refresh();
      setConfirm(undefined);
    },
    onError: refresh,
  });
  const configure = useMutation({
    mutationFn: (task: Task) =>
      result(
        api.PUT("/v3/settings/ai/tasks/{task_code}", {
          params: { path: { task_code: task.code } },
          body: { version: task.version, enabled: !task.enabled },
        }),
      ),
    onSuccess: refresh,
    onError: refresh,
  });
  const switching = configure.isPending || toggleGlobal.isPending;
  const count =
    (confirm?.enabled
      ? tasks.data?.active_task_count
      : confirm?.saved_task_codes?.length) ?? 0;
  return (
    <>
      <Card className="p18-card" title={a.title}>
        <State query={tasks} />
        {global && (
          <div className="stack">
            {canEdit ? (
              <Switch
                label={global.enabled ? a.globalOn : a.globalOff}
                checked={global.enabled ?? true}
                disabled={switching}
                onChange={() => {
                  toggleGlobal.reset();
                  setConfirm(global);
                }}
              />
            ) : (
              <strong>{global.enabled ? a.globalOn : a.globalOff}</strong>
            )}
            <Changed value={global} />
            {!canEdit && <p className="muted">{a.adminOnly}</p>}
          </div>
        )}
      </Card>
      <Dialog
        title={confirm?.enabled ? a.pause : a.resume}
        description={
          confirm?.enabled ? a.pauseConfirm(count) : a.resumeConfirm(count)
        }
        open={!!confirm}
        onOpenChange={(open) => {
          if (!open && !toggleGlobal.isPending) setConfirm(undefined);
        }}
      >
        <Failure error={toggleGlobal.error} />
        <Button
          variant={confirm?.enabled ? "danger" : "primary"}
          disabled={switching || confirm?.version !== global?.version}
          onClick={() => {
            if (confirm) toggleGlobal.mutate(confirm);
          }}
        >
          {confirm?.enabled ? a.pause : a.resume}
        </Button>
      </Dialog>
      {limits}
      {global && (
        <Card className="p18-card" title={t.taskRoutes}>
          <Failure error={configure.error} />
          <div className="ai-function-list">
            {taskList.map((task) => {
              const taskBudget = rows(budgets.data?.budgets).find(
                (item) => item.scope === "task" && item.scope_key === task.code,
              );
              const images = task.code === "card_images";
              const discovery = task.code === "supplier_discovery";
              return (
                <article
                  className="ai-function"
                  key={task.code}
                  aria-label={task.label}
                >
                  <h3>{task.label}</h3>
                  {canEdit && !task.managed_separately ? (
                    <Switch
                      label={task.enabled ? a.enabled : a.disabled}
                      ariaLabel={`${task.enabled ? a.enabled : a.disabled} · ${task.label}`}
                      checked={task.enabled}
                      disabled={switching || !global.enabled}
                      onChange={() => configure.mutate(task)}
                    />
                  ) : (
                    <span>{task.enabled ? a.enabled : a.disabled}</span>
                  )}
                  {images ? (
                    <small className="muted">{a.imageRunner}</small>
                  ) : task.managed_separately ? (
                    <small className="muted">{a.managedSeparately}</small>
                  ) : !task.version ? (
                    <small className="muted">{a.notConfigured}</small>
                  ) : !global.enabled && canEdit ? (
                    <small className="muted">{a.paused}</small>
                  ) : null}
                  <dl className="ai-function-budget">
                    <div>
                      <dt>{a.monthBudget}</dt>
                      <dd>
                        {task.monthly_budget == null ? (
                          a.noBudget
                        ) : (
                          <Value value={task.monthly_budget} />
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>{discovery ? a.estimatedMonthSpent : a.monthSpent}</dt>
                      <dd>
                        <Value value={task.monthly_spent} />
                      </dd>
                    </div>
                  </dl>
                  <Changed value={task} />
                  {canEdit && !discovery && (
                    <Button
                      disabled={!budgets.data}
                      onClick={() =>
                        setBudget(
                          taskBudget ?? {
                            scope: "task",
                            scope_key: task.code,
                            monthly_limit: "",
                            version: 0,
                          },
                        )
                      }
                    >
                      {task.monthly_budget == null
                        ? a.configureBudget
                        : a.editBudget}
                    </Button>
                  )}
                </article>
              );
            })}
          </div>
        </Card>
      )}
      {canEdit && (
        <>
          <Card
            className="p18-card"
            title={t.budgets}
            aside={
              <Button
                type="button"
                onClick={() =>
                  setBudget({
                    version: 0,
                    scope: "tenant",
                    scope_key: "*",
                    monthly_limit: "",
                  })
                }
              >
                {t.create}
              </Button>
            }
          >
            <State query={budgets} />
            {budgets.data && (
              <Table
                label={t.budgets}
                headings={[
                  t.scope,
                  a.budgetTarget,
                  t.limit,
                  t.spent,
                  t.reserved,
                  t.actions,
                ]}
              >
                {rows(budgets.data.budgets).map((v) => (
                  <tr key={`${text(v.scope)}-${text(v.scope_key)}`}>
                    <th scope="row">
                      {t.scopes[text(v.scope) as keyof typeof t.scopes]}
                    </th>
                    <td>
                      {text(
                        v.scope_label,
                        t.scopes[text(v.scope) as keyof typeof t.scopes],
                      )}
                    </td>
                    <td>
                      <Value value={v.monthly_limit} />
                    </td>
                    <td>
                      <Value value={v.spent} />
                    </td>
                    <td>
                      <Value value={v.reserved} />
                    </td>
                    <td>
                      <Button type="button" onClick={() => setBudget(v)}>
                        {t.edit}
                      </Button>
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
          <Card
            className="p18-card"
            title={a.requests}
            aside={
              <Button type="button" onClick={() => setPrompt({})}>
                {a.newRequest}
              </Button>
            }
          >
            <State query={prompts} />
            {prompts.data && (
              <Table
                label={a.requests}
                headings={[t.name, a.taskType, t.version, t.actions]}
              >
                {prompts.data.map((v) => (
                  <tr key={text(v.id)}>
                    <th scope="row">{text(v.title)}</th>
                    <td>
                      {taskLabels.get(text(v.task_code)) ?? a.unknownTask}
                    </td>
                    <td>{text(v.latest_revision)}</td>
                    <td>
                      <Button type="button" onClick={() => setPrompt(v)}>
                        {t.history}
                      </Button>
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
          <Dialog
            description={t.aiAdmin}
            open={!!budget}
            onOpenChange={(open) => {
              if (!open) setBudget(undefined);
            }}
            title={t.budgets}
          >
            {budget && (
              <Budget
                initial={budget}
                users={rows(budgets.data?.budget_users)}
                tasks={taskList.filter((task) => task.code !== "supplier_discovery")}
                done={() => {
                  setBudget(undefined);
                  void refresh();
                }}
              />
            )}
          </Dialog>
          <Dialog
            description={t.localEvaluation}
            open={!!prompt}
            onOpenChange={(open) => {
              if (!open) setPrompt(undefined);
            }}
            title={prompt?.id ? t.history : a.newRequest}
          >
            {prompt && (
              <Prompt
                key={text(prompt.id, "new")}
                family={prompt}
                done={() => {
                  setPrompt(undefined);
                  void refresh();
                }}
              />
            )}
          </Dialog>
        </>
      )}
    </>
  );
}
function Budget({
  initial,
  users,
  tasks,
  done,
}: {
  initial: Row;
  users: Row[];
  tasks: Task[];
  done: () => void;
}) {
  const [scope, setScope] = useState(
      text(initial.scope) as "tenant" | "task" | "user",
    ),
    [scopeKey, setScopeKey] = useState(text(initial.scope_key)),
    [limit, setLimit] = useState(text(initial.monthly_limit, ""));
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/ai/budgets", {
          body: {
            version: Number(initial.version),
            scope,
            scope_key: scope === "tenant" ? "*" : scopeKey,
            monthly_limit: limit,
          },
        }),
      ),
    onSuccess: done,
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <FormSection>
        <fieldset disabled={Number(initial.version) > 0}>
          <Select
            label={t.scope}
            value={scope}
            options={Object.entries(t.scopes).map(([value, label]) => ({
              value,
              label,
            }))}
            onChange={(v) => {
              setScope(v as typeof scope);
              setScopeKey(v === "tenant" ? "*" : "");
            }}
          />
        </fieldset>
        {scope === "user" ? (
          <fieldset disabled={Number(initial.version) > 0}>
            <Select
              label={t.scopes.user}
              value={scopeKey}
              options={users.map((v) => ({
                value: text(v.key),
                label: text(v.label),
              }))}
              onChange={setScopeKey}
            />
          </fieldset>
        ) : (
          scope === "task" && (
            <Select
              label={a.taskType}
              value={scopeKey}
              disabled={Number(initial.version) > 0}
              onChange={setScopeKey}
              options={tasks.map((task) => ({
                value: task.code,
                label: task.label,
              }))}
            />
          )
        )}
        <Input
          label={t.limit}
          type="number"
          min={0}
          step="0.0001"
          value={limit}
          onChange={(e) => setLimit(e.target.value)}
          required
        />
        <Failure error={mutation.error} />
        <Button
          type="submit"
          disabled={mutation.isPending || (scope !== "tenant" && !scopeKey)}
        >
          {t.save}
        </Button>
      </FormSection>
    </form>
  );
}
function Prompt({ family, done }: { family: Row; done: () => void }) {
  const client = useQueryClient();
  const versions = useQuery({
    queryKey: [...adminKey, "prompt-versions", family.id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/ai/prompts/{family_id}/versions", {
          params: { path: { family_id: text(family.id) } },
        }),
      ),
    enabled: !!family.id,
  });
  const evals = useQuery({
    queryKey: [...adminKey, "prompt-evals", family.id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/ai/prompts/{family_id}/evals", {
          params: { path: { family_id: text(family.id) } },
        }),
      ),
    enabled: !!family.id,
  });
  const tasks = useQuery({
    queryKey: [...adminKey, "prompt-tasks"],
    queryFn: () => result(api.GET("/v3/settings/ai/prompts/tasks")),
  });
  const [code] = useState(
      () => `request_${crypto.randomUUID().replaceAll("-", "")}`,
    ),
    [title, setTitle] = useState(""),
    [taskCode, setTaskCode] = useState(""),
    [dataClass, setDataClass] = useState<"public" | "internal" | "pd">(
      "internal",
    );
  const [template, setTemplate] = useState(""),
    [schema, setSchema] = useState('{"type":"object","properties":{}}'),
    [examples, setExamples] = useState("[]");
  const [selected, setSelected] = useState<Row>(),
    [version, setVersion] = useState(Number(family.version));
  const save = useMutation({
    mutationFn: () => {
      const body = {
        template,
        output_schema: parseObject(schema),
        examples: JSON.parse(examples) as Record<string, unknown>[],
      };
      return family.id
        ? result(
            api.POST("/v3/settings/ai/prompts/{family_id}/versions", {
              params: { path: { family_id: text(family.id) } },
              body: { ...body, version },
            }),
          )
        : result(
            api.POST("/v3/settings/ai/prompts", {
              body: {
                ...body,
                code,
                title,
                task_code: taskCode,
                data_class: dataClass,
              },
            }),
          );
    },
    onSuccess: done,
  });
  const action = useMutation({
    mutationFn: async (activate: boolean) => {
      if (!selected) return;
      if (activate) {
        const run = evals.data?.find(
          (v) => v.prompt_version_id === selected.id,
        );
        const value = await result(
          api.POST("/v3/settings/ai/prompts/{family_id}/activate", {
            params: { path: { family_id: text(family.id) } },
            body: {
              version,
              prompt_version_id: text(selected.id),
              eval_run_id: text(run?.id, ""),
            },
          }),
        );
        setVersion(Number(value.version));
      } else
        await result(
          api.POST("/v3/settings/ai/prompts/versions/{version_id}/evaluate", {
            params: { path: { version_id: text(selected.id) } },
            body: { synthetic: true, provided_outputs: {} },
          }),
        );
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: adminKey });
    },
  });
  return (
    <div className="stack">
      {!!family.id && (
        <>
          <State query={versions} />
          <State query={evals} />
          <Table
            label={t.history}
            headings={[t.version, t.lastSuccess, t.actions]}
          >
            {versions.data?.map((v) => (
              <tr key={text(v.id)}>
                <th scope="row">{text(v.revision)}</th>
                <td>
                  <DateValue value={v.created_at} time />
                </td>
                <td>
                  <Button
                    type="button"
                    onClick={() => {
                      setSelected(v);
                      setTemplate(text(v.template));
                      setSchema(JSON.stringify(v.output_schema, null, 2));
                      setExamples(JSON.stringify(v.examples, null, 2));
                    }}
                  >
                    {t.edit}
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
          {selected && (
            <>
              <pre className="p18-text">{text(selected.template)}</pre>
              <p className="muted">{t.localEvaluation}</p>
              <div className="p18-actions">
                <Button
                  type="button"
                  disabled={action.isPending}
                  onClick={() => action.mutate(false)}
                >
                  {t.evaluate}
                </Button>
                <Button
                  type="button"
                  disabled={
                    action.isPending ||
                    !record(
                      evals.data?.find(
                        (v) => v.prompt_version_id === selected.id,
                      )?.metrics,
                    ).passed
                  }
                  onClick={() => action.mutate(true)}
                >
                  {t.activate}
                </Button>
              </div>
              <Failure error={action.error} />
              {evals.data
                ?.filter((v) => v.prompt_version_id === selected.id)
                .map((v) => (
                  <p key={text(v.id)}>
                    {t.status}: {record(v.metrics).passed ? t.saved : t.error} ·{" "}
                    <DateValue value={v.created_at} time />
                  </p>
                ))}
            </>
          )}
        </>
      )}
      <form
        className="p18-form"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <FormSection>
          {!family.id && (
            <>
              <Input
                label={t.name}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                minLength={3}
                maxLength={200}
              />
              <State query={tasks} />
              <Select
                label={a.taskType}
                value={taskCode}
                onChange={(value) => {
                  setTaskCode(value);
                  const suite = tasks.data?.find(
                    (item) => item.task_code === value,
                  );
                  if (suite?.schema)
                    setSchema(JSON.stringify(suite.schema, null, 2));
                }}
                options={(tasks.data ?? []).map((v) => ({
                  value: text(v.task_code),
                  label: text(v.title),
                }))}
              />
              <Select
                label={t.dataClass}
                value={dataClass}
                onChange={(v) => setDataClass(v as typeof dataClass)}
                options={Object.entries(t.classes).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
            </>
          )}
          <Textarea
            label={a.requestText}
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
            required
            minLength={10}
            maxLength={20000}
          />
          <Textarea
            label={t.schema}
            value={schema}
            onChange={(e) => setSchema(e.target.value)}
            required
          />
          <Textarea
            label={t.examples}
            value={examples}
            onChange={(e) => setExamples(e.target.value)}
            required
          />
          <Failure error={save.error} />
          <Button
            type="submit"
            disabled={save.isPending || (!family.id && !taskCode)}
          >
            {family.id ? t.newVersion : t.create}
          </Button>
        </FormSection>
      </form>
    </div>
  );
}
