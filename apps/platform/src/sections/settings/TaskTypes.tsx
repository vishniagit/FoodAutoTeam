import { k10Result } from "../automation/data";
import { K10Failure } from "../automation/Failure";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { SidePanel } from "../../ui/SidePanel";
import {
  Badge,
  Button,
  Input,
  Select,
  Switch,
  EmptyState,
} from "../../ui/primitives";
import { State } from "../../ui/Operations";
import { ReorderList } from "../../ui/DragDrop";
import { k10 as t } from "../automation/copy";
import {
  typesKey,
  useCompanyTypes,
  type CompanyType,
  type TypeInput,
  type Choice,
} from "../automation/data";
import "../automation/k10.css";

export default function TaskTypes({ me }: { me: Me }) {
  const query = useCompanyTypes(true);
  const builtins = useQuery({
    queryKey: [...typesKey, "builtin"],
    queryFn: () =>
      k10Result<components["schemas"]["TaskToolsTemplates"]>(
        api.GET("/v3/tasks/tools/templates"),
      ),
  });
  const [editing, setEditing] = useState<CompanyType | "new">();
  const writable =
    me.permissions.includes("automation.write") && query.data?.can_configure;
  return (
    <section className="stack k10-page" aria-label={t.types}>
      <div className="row-between">
        <div>
          <h2>{t.types}</h2>
          <p className="muted">{t.typesHint}</p>
        </div>
        {writable && (
          <Button onClick={() => setEditing("new")}>{t.newType}</Button>
        )}
      </div>
      {!writable && query.data && <p className="muted">{t.readOnly}</p>}
      <State query={query} />
      <State query={builtins} />
      {query.data && !query.data.items.length && (
        <EmptyState title={t.emptyTypes} reason={t.emptyTypesReason} />
      )}
      {query.data?.items.map((type) => (
        <article className="k10-rule" key={type.code}>
          <div className="k10-rule-title">
            <strong>{type.name}</strong>
            <div className="k10-actions">
              <Badge>{type.active ? t.custom : t.hidden}</Badge>
              <Button
                onClick={() => setEditing(type)}
                aria-label={`${t.edit}: ${type.name}`}
              >
                {t.edit}
              </Button>
            </div>
          </div>
          <div className="k10-meta">
            <span>
              {t.executor}: {query.data.roles.find((r) => r.id === type.role)?.label ?? t.executorRoleUnavailable}
            </span>
            <span>{t.priority}: {t.priorities[type.priority].toLocaleLowerCase("ru-RU")}</span>
            <span>
              {t.dueDays}: {type.due_days ?? t.noDue}
            </span>
            <span>
              {t.stages}: {type.stages.join(" → ") || t.noStage}
            </span>
          </div>
        </article>
      ))}
      {builtins.data?.items.map((type) => (
        <article className="k10-rule" key={type.code}>
          <strong>{type.title}</strong>
          <small className="muted">{t.builtin}</small>
          <div className="k10-meta">
            <span>{t.executor}: {type.role_name}</span>
          </div>
          {!!type.steps.length && (
            <ol>
              {type.steps.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
          )}
        </article>
      ))}
      {editing && query.data && (
        <TypeEditor
          key={typeof editing === "string" ? editing : editing.code}
          initial={editing}
          writable={!!writable}
          roles={query.data.roles}
          close={() => setEditing(undefined)}
        />
      )}
    </section>
  );
}
function TypeEditor({
  initial,
  writable,
  roles,
  close,
}: {
  initial: CompanyType | "new";
  writable: boolean;
  roles: Choice[];
  close: () => void;
}) {
  const existing = initial === "new" ? undefined : initial;
  const [body, setBody] = useState<TypeInput>(() =>
    existing
      ? {
          name: existing.name,
          role: existing.role,
          priority: existing.priority,
          due_days: existing.due_days,
          checklist: existing.checklist,
          stages: existing.stages,
        }
      : {
          name: "",
          role: roles[0]?.id ?? "",
          priority: "normal",
          due_days: null,
          checklist: [],
          stages: [],
        },
  );
  const [active, setActive] = useState(existing?.active ?? true),
    [invalid, setInvalid] = useState(false);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      existing
        ? k10Result(
            api.PATCH("/v3/task-types/company/{code}", {
              params: { path: { code: existing.code } },
              body: {
                ...body,
                name: body.name.trim(),
                version: existing.version,
                active,
              },
            }),
          )
        : k10Result(
            api.POST("/v3/task-types/company", {
              body: { ...body, name: body.name.trim() },
            }),
          ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: typesKey });
      close();
    },
    onError: () => client.invalidateQueries({ queryKey: typesKey }),
  });
  function submit() {
    const valid =
      !!body.name.trim() &&
      !!body.role &&
      (body.due_days == null ||
        (Number.isInteger(body.due_days) &&
          body.due_days >= 0 &&
          body.due_days <= 365)) &&
      [body.checklist, body.stages].every((list) =>
        list?.every((s) => s.trim()),
      );
    setInvalid(!valid);
    if (valid) save.mutate();
  }
  return (
    <SidePanel
      open
      close={() => {
        if (!save.isPending) close();
      }}
      title={existing?.name ?? t.newType}
      description={t.typesHint}
      footer={
        writable ? (
          <Button disabled={save.isPending} onClick={submit}>
            {t.save}
          </Button>
        ) : undefined
      }
    >
      <form
        className="k10-editor"
        onSubmit={(e) => {
          e.preventDefault();
          if (writable) submit();
        }}
      >
        <fieldset disabled={!writable || save.isPending}>
          <legend>{t.editType}</legend>
          <div className="stack">
            <Input
              label={t.name}
              value={body.name}
              required
              maxLength={120}
              onChange={(e) => setBody({ ...body, name: e.target.value })}
            />
            <Select
              label={t.role}
              value={body.role}
              options={roles.map((r) => ({ value: r.id, label: r.label }))}
              onChange={(role) => setBody({ ...body, role })}
            />
            <Select
              label={t.priority}
              value={body.priority}
              options={Object.entries(t.priorities).map(([value, label]) => ({
                value,
                label,
              }))}
              onChange={(priority) =>
                setBody({
                  ...body,
                  priority: priority as TypeInput["priority"],
                })
              }
            />
            <Input
              label={t.dueDays}
              type="number"
              min={0}
              max={365}
              value={body.due_days ?? ""}
              onChange={(e) =>
                setBody({
                  ...body,
                  due_days:
                    e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
            {existing && (
              <Switch
                label={t.hide}
                checked={!active}
                onChange={(hidden) => setActive(!hidden)}
              />
            )}
          </div>
        </fieldset>
        <OrderedText
          label={t.checklist}
          items={body.checklist ?? []}
          limit={30}
          length={200}
          disabled={!writable || save.isPending}
          change={(checklist) => setBody({ ...body, checklist })}
        />
        <OrderedText
          label={t.stages}
          items={body.stages ?? []}
          limit={12}
          length={60}
          disabled={!writable || save.isPending}
          change={(stages) => setBody({ ...body, stages })}
        />
        {invalid && <p role="alert">{t.invalidType}</p>}
        <K10Failure error={save.error} />
      </form>
    </SidePanel>
  );
}
function OrderedText({
  label,
  items,
  limit,
  length,
  disabled,
  change,
}: {
  label: string;
  items: string[];
  limit: number;
  length: number;
  disabled: boolean;
  change: (items: string[]) => void;
}) {
  return (
    <fieldset disabled={disabled}>
      <legend>
        {label} · {items.length}/{limit}
      </legend>
      <ReorderList
        items={items}
        label={label}
        disabled={disabled}
        onChange={change}
        render={(item, index) => (
          <>
            <Input
              label={`${label}: ${index + 1}`}
              value={item}
              maxLength={length}
              required
              onChange={(e) =>
                change(
                  items.map((old, i) => (i === index ? e.target.value : old)),
                )
              }
            />
            <Button
              type="button"
              onClick={() => change(items.filter((_, i) => i !== index))}
              aria-label={`${t.remove}: ${label} ${index + 1}`}
            >
              {t.remove}
            </Button>
          </>
        )}
      />
      <Button
        type="button"
        disabled={disabled || items.length >= limit}
        onClick={() => change([...items, ""])}
      >
        {t.add}: {label}
      </Button>
    </fieldset>
  );
}
