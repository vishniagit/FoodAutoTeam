import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { q9 as t } from "../../i18n/q9";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { SidePanel } from "../../ui/SidePanel";
import { useCustomFields } from "../../ui/CustomFields";
import {
  customizationKey,
  customizationResult,
  type CustomField,
  type Entity,
  type FieldType,
} from "../../ui/customization-api";
export default function CustomFieldSettings({ me }: { me: Me }) {
  const entities = (Object.keys(t.entities) as Entity[]).filter((entity) =>
    me.permissions.includes(
      {
        product: "catalog.read",
        task: "tasks.read",
        supplier: "suppliers.read",
        expense: "finance.read",
      }[entity],
    ),
  );
  const [entity, setEntity] = useState<Entity>(entities[0] ?? "task");
  return (
    <div className="stack">
      <Tabs
        label={t.fields}
        value={entity}
        onChange={(v) => setEntity(v as Entity)}
        items={entities.map((value) => ({
          value,
          label: t.entities[value],
          content:
            entity === value ? (
              <Fields key={value} entity={value} />
            ) : undefined,
        }))}
      />
    </div>
  );
}
function Fields({ entity }: { entity: Entity }) {
  const query = useCustomFields(entity, true),
    client = useQueryClient();
  const [edit, setEdit] = useState<CustomField | null | undefined>(),
    [drag, setDrag] = useState<string>(),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const canConfigure = query.data?.can_configure === true,
    items = query.data?.items ?? [];
  async function patch(
    field: CustomField,
    patch: { active?: boolean; position?: number },
  ) {
    return customizationResult(
      api.PATCH("/v3/custom-fields/{identity}", {
        params: { path: { identity: field.id } },
        body: { version: field.version, ...patch },
      }),
    );
  }
  async function move(id: string, target: number) {
    const old = items.findIndex((f) => f.id === id);
    if (old < 0 || old === target) return;
    const next = [...items],
      [field] = next.splice(old, 1);
    next.splice(target, 0, field);
    setBusy(true);
    setError("");
    try {
      for (let i = 0; i < next.length; i++)
        if (next[i].position !== i) await patch(next[i], { position: i });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      await client.invalidateQueries({ queryKey: customizationKey });
      setBusy(false);
    }
  }
  return (
    <section className="stack">
      {canConfigure ? (
        <>
          <Button onClick={() => setEdit(null)}>{t.create}</Button>
          <p className="muted small">{t.orderHelp}</p>
        </>
      ) : (
        query.data && <p className="muted small">{t.readOnly}</p>
      )}
      {(error || query.error) && (
        <p role="alert">{error || query.error?.message}</p>
      )}
      {query.isPending && <p role="status">{t.pending}</p>}
      {query.data && !items.length && <p className="muted">{t.noFields}</p>}
      <ul className="q9-field-list">
        {items.map((field, i) => (
          <li
            key={field.id}
            draggable={canConfigure && !busy}
            onDragStart={(e) => {
              setDrag(field.id);
              e.dataTransfer.setData("text/plain", field.id);
            }}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              if (canConfigure && !busy && drag) void move(drag, i);
              setDrag(undefined);
            }}
          >
            <div className="grow">
              <strong>{field.label}</strong>
              <span className="small muted">
                {t.types[field.type]}
                {field.active ? "" : ` · ${t.hidden}`}
              </span>
            </div>
            {canConfigure && (
              <div className="row">
                <Button
                  size="compact"
                  aria-label={`${t.up}: ${field.label}`}
                  disabled={busy || i === 0}
                  onClick={() => void move(field.id, i - 1)}
                >
                  ↑
                </Button>
                <Button
                  size="compact"
                  aria-label={`${t.down}: ${field.label}`}
                  disabled={busy || i === items.length - 1}
                  onClick={() => void move(field.id, i + 1)}
                >
                  ↓
                </Button>
                <Button size="compact" onClick={() => setEdit(field)}>
                  {t.edit}
                </Button>
                <Button
                  size="compact"
                  disabled={busy}
                  onClick={() => {
                    setBusy(true);
                    setError("");
                    void patch(field, { active: !field.active })
                      .catch((e: Error) => setError(e.message))
                      .finally(() => {
                        setBusy(false);
                        void client.invalidateQueries({
                          queryKey: customizationKey,
                        });
                      });
                  }}
                >
                  {field.active ? t.hide : t.show}
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <SidePanel
        open={edit !== undefined}
        close={() => setEdit(undefined)}
        title={edit ? t.edit : t.create}
        description={t.fields}
      >
        {edit !== undefined && (
          <FieldForm
            key={edit?.id ?? "new"}
            entity={entity}
            field={edit}
            done={() => setEdit(undefined)}
          />
        )}
      </SidePanel>
    </section>
  );
}
function FieldForm({
  entity,
  field,
  done,
}: {
  entity: Entity;
  field: CustomField | null;
  done: () => void;
}) {
  const client = useQueryClient(),
    [label, setLabel] = useState(field?.label ?? ""),
    [type, setType] = useState<FieldType>(field?.type ?? "text"),
    [options, setOptions] = useState(field?.options.join("\n") ?? ""),
    [required, setRequired] = useState(field?.required ?? false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        const body = {
          label: label.trim(),
          options: options
            .split("\n")
            .map((v) => v.trim())
            .filter(Boolean),
          required,
        };
        void customizationResult(
          field
            ? api.PATCH("/v3/custom-fields/{identity}", {
                params: { path: { identity: field.id } },
                body: { ...body, version: field.version },
              })
            : api.POST("/v3/custom-fields", {
                body: { ...body, entity, type },
              }),
        )
          .then(async () => {
            await client.invalidateQueries({ queryKey: customizationKey });
            done();
          })
          .catch((e: Error) => setError(e.message))
          .finally(() => setBusy(false));
      }}
    >
      <Input
        label={t.name}
        value={label}
        required
        maxLength={80}
        onChange={(e) => setLabel(e.target.value)}
      />
      {field ? (
        <p>
          {t.type}: {t.types[type]}
        </p>
      ) : (
        <Select
          label={t.type}
          value={type}
          onChange={(v) => setType(v as FieldType)}
          options={Object.entries(t.types).map(([value, label]) => ({
            value,
            label,
          }))}
        />
      )}
      {type === "select" && (
        <label className="field">
          <span>{t.options}</span>
          <textarea
            className="input"
            required
            value={options}
            onChange={(e) => setOptions(e.target.value)}
          />
        </label>
      )}
      <label className="row">
        <Checkbox
          label={t.required}
          checked={required}
          onChange={setRequired}
        />
        {t.required}
      </label>
      {error && <p role="alert">{error}</p>}
      <Button type="submit" disabled={busy || !label.trim()}>
        {field ? t.save : t.create}
      </Button>
    </form>
  );
}
