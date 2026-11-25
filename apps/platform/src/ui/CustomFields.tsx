import { useState, useSyncExternalStore, useContext } from "react";
import {
  QueryClientContext,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../api/client";
import { sessionKey, type Me } from "../shell/model";
import { q9 as t } from "../i18n/q9";
import { Button, Input, Select } from "./primitives";
import { Popover } from "./overlays";
import {
  customizationKey,
  customizationResult,
  readFields,
  readValues,
  type CustomField,
  type Entity,
  type FieldValue,
  type FieldValues,
  type ObjectValues,
} from "./customization-api";
import {
  fieldText,
  matchesCustomFilters,
  type CustomFilter,
} from "./custom-field-model";

export function useCustomizationOwner() {
  const client = useContext(QueryClientContext);
  return useSyncExternalStore(
    (fn) =>
      client
        ? client.getQueryCache().subscribe((event) => {
            if (
              event.type === "updated" &&
              event.query.queryKey[0] === sessionKey[0]
            )
              fn();
          })
        : () => {},
    () => client?.getQueryData<Me>(sessionKey),
  );
}
export function useCustomFields(entity?: Entity, all = false) {
  const me = useCustomizationOwner();
  return useQuery({
    queryKey: [
      ...customizationKey,
      me?.tenant_id,
      me?.id,
      "fields",
      entity,
      all,
    ],
    queryFn: () => readFields(entity!, all),
    enabled: !!entity && !!me,
  });
}
export function useCustomValues(
  entity: Entity | undefined,
  ids: string[],
  enabled = true,
) {
  const me = useCustomizationOwner();
  const unique = [...new Set(ids)].filter(Boolean).sort();
  const chunks = Array.from(
    { length: Math.ceil(unique.length / 500) },
    (_, i) => unique.slice(i * 500, (i + 1) * 500),
  );
  const queries = useQueries({
    queries: chunks.map((chunk) => ({
      queryKey: [
        ...customizationKey,
        me?.tenant_id,
        me?.id,
        "values",
        entity,
        chunk,
      ],
      queryFn: () => readValues(entity!, chunk),
      enabled: !!entity && !!me && enabled,
    })),
  });
  return {
    items: Object.assign(
      {},
      ...queries.map((q) => q.data?.items ?? {}),
    ) as FieldValues,
    error: queries.find((q) => q.error)?.error,
    pending: !!entity && enabled && queries.some((q) => q.isPending),
  };
}
export function CustomFieldFilters({
  fields,
  filters,
  change,
  serverFiltered = false,
}: {
  fields: CustomField[];
  filters: CustomFilter[];
  change: (filters: CustomFilter[]) => void;
  serverFiltered?: boolean;
}) {
  if (!fields.length) return null;
  return (
    <Popover
      contentClassName="q9-filter-popover"
      title={t.filters}
      trigger={
        <Button size="compact">
          {t.filters}
          {filters.length ? ` · ${filters.length}` : ""}
        </Button>
      }
    >
      <div className="stack q9-field-filters">
        {!serverFiltered && <p className="small muted">{t.pageOnly}</p>}
        {filters.map((filter, index) => {
          const field = fields.find((f) => f.key === filter.key);
          const patch = (value: Partial<CustomFilter>) =>
            change(
              filters.map((f, i) => (i === index ? { ...f, ...value } : f)),
            );
          return (
            <fieldset className="stack" key={index}>
              <legend>{field?.label}</legend>
              <Select
                label={t.field}
                value={filter.key}
                onChange={(key) =>
                  patch({ key, value: "", from: "", to: "", op: "eq" })
                }
                options={fields.map((f) => ({ value: f.key, label: f.label }))}
              />
              <Select
                label={t.operator}
                value={filter.op}
                onChange={(op) => patch({ op: op as CustomFilter["op"] })}
                options={Object.entries(t.operators)
                  .filter(
                    ([key]) =>
                      key !== "range" ||
                      ["number", "date"].includes(field?.type ?? ""),
                  )
                  .map(([value, label]) => ({ value, label }))}
              />
              {filter.op === "eq" &&
                (field?.type === "select" || field?.type === "bool" ? (
                  <Select
                    label={t.value}
                    value={filter.value || "__none"}
                    onChange={(value) =>
                      patch({ value: value === "__none" ? "" : value })
                    }
                    options={[
                      { value: "__none", label: t.all },
                      ...(field.type === "bool"
                        ? [
                            { value: "true", label: t.yes },
                            { value: "false", label: t.no },
                          ]
                        : field.options.map((value) => ({
                            value,
                            label: value,
                          }))),
                    ]}
                  />
                ) : (
                  <Input
                    label={t.value}
                    type={field?.type === "date" ? "date" : "text"}
                    value={filter.value ?? ""}
                    onChange={(e) => patch({ value: e.target.value })}
                  />
                ))}
              {filter.op === "range" && (
                <>
                  <Input
                    label={t.from}
                    type={field?.type === "date" ? "date" : "text"}
                    value={filter.from ?? ""}
                    onChange={(e) => patch({ from: e.target.value })}
                  />
                  <Input
                    label={t.to}
                    type={field?.type === "date" ? "date" : "text"}
                    value={filter.to ?? ""}
                    onChange={(e) => patch({ to: e.target.value })}
                  />
                </>
              )}
              <Button
                onClick={() => change(filters.filter((_, i) => i !== index))}
              >
                {t.remove}
              </Button>
            </fieldset>
          );
        })}
        <Select
          label={t.field}
          value="__add"
          onChange={(key) => change([...filters, { key, op: "filled" }])}
          options={[
            { value: "__add", label: t.field },
            ...fields
              .filter((f) => !filters.some((v) => v.key === f.key))
              .map((f) => ({ value: f.key, label: f.label })),
          ]}
        />
        {!!filters.length && (
          <Button onClick={() => change([])}>{t.clear}</Button>
        )}
      </div>
    </Popover>
  );
}
export function CustomFieldValue({
  field,
  entry,
}: {
  field: CustomField;
  entry?: FieldValue;
}) {
  const value = fieldText(field, entry);
  return field.type === "url" &&
    typeof entry?.value === "string" &&
    /^https?:\/\//i.test(entry.value) ? (
    <a
      href={entry.value}
      target="_blank"
      rel="noopener noreferrer"
      title={entry.value}
    >
      {value}
    </a>
  ) : (
    <span title={value}>{value}</span>
  );
}
export function CustomFields({
  entity,
  objectId,
  canWrite,
  scope,
}: {
  entity: Entity;
  objectId: string;
  canWrite?: boolean;
  scope?: string | null;
}) {
  const me = useCustomizationOwner(),
    fields = useCustomFields(entity),
    values = useCustomValues(entity, [objectId], !!fields.data?.items.length);
  const visibleFields = (fields.data?.items ?? []).filter(
    (field) => entity !== "task" || !field.scope || field.scope === scope,
  );
  const permission = {
    product: "catalog.write",
    task: "tasks.write",
    supplier: "suppliers.write",
    expense: "finance.write",
  }[entity];
  const editable = (canWrite ?? true) && !!me?.permissions.includes(permission);
  return (
    <section className="stack q9-custom-fields" aria-label={t.fields}>
      <h3>{t.fields}</h3>
      {(fields.error || values.error) && (
        <p role="alert">{(fields.error || values.error)?.message}</p>
      )}
      {fields.isPending || values.pending ? (
        <p role="status">{t.pending}</p>
      ) : fields.data && !visibleFields.length ? (
        <p className="muted small">{t.noFields}</p>
      ) : (
        visibleFields.map((field) => (
          <FieldEditor
            key={`${field.key}:${objectId}`}
            field={field}
            entity={entity}
            objectId={objectId}
            entry={values.items[objectId]?.[field.key]}
            editable={editable}
          />
        ))
      )}
    </section>
  );
}
function FieldEditor({
  field,
  entity,
  objectId,
  entry,
  editable,
}: {
  field: CustomField;
  entity: Entity;
  objectId: string;
  entry?: FieldValue;
  editable: boolean;
}) {
  const client = useQueryClient(),
    [editing, setEditing] = useState(false),
    [draft, setDraft] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function save(value: unknown) {
    setBusy(true);
    setError("");
    try {
      await customizationResult<ObjectValues>(
        api.PUT("/v3/custom-fields/values/{entity}/{object_id}", {
          params: { path: { entity, object_id: objectId } },
          body: {
            values: { [field.key]: value },
            versions: { [field.key]: entry?.version ?? 0 },
          },
        }),
      );
      await client.invalidateQueries({ queryKey: customizationKey });
      setEditing(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!editable)
    return (
      <div className="q9-field-read">
        <span className="muted">{field.label}</span>
        <CustomFieldValue field={field} entry={entry} />
      </div>
    );
  return (
    <div className="stack q9-field-editor">
      {editing ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void save(
              draft === ""
                ? null
                : field.type === "bool"
                  ? draft === "true"
                  : draft,
            );
          }}
        >
          {field.type === "select" || field.type === "bool" ? (
            <Select
              label={field.label}
              value={draft || "__empty"}
              onChange={(value) => setDraft(value === "__empty" ? "" : value)}
              options={[
                { value: "__empty", label: t.empty },
                ...(field.type === "bool"
                  ? [
                      { value: "true", label: t.yes },
                      { value: "false", label: t.no },
                    ]
                  : field.options.map((value) => ({ value, label: value }))),
              ]}
            />
          ) : (
            <Input
              label={field.label}
              type={
                field.type === "date"
                  ? "date"
                  : field.type === "url"
                    ? "url"
                    : "text"
              }
              inputMode={field.type === "number" ? "decimal" : undefined}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
          )}
          <div className="row">
            <Button type="submit" disabled={busy}>
              {t.save}
            </Button>
            <Button
              type="button"
              onClick={() => {
                setEditing(false);
                setError("");
              }}
              disabled={busy}
            >
              {t.cancel}
            </Button>
          </div>
        </form>
      ) : (
        <div className="q9-field-read">
          <span>
            {field.label}
            {field.required ? " *" : ""}
          </span>
          {field.type === "bool" ? (
            <label className="row">
              <input
                type="checkbox"
                role="switch"
                aria-label={field.label}
                checked={entry?.value === true}
                disabled={busy}
                onChange={(e) => void save(e.target.checked)}
              />
              {fieldText(field, entry)}
            </label>
          ) : (
            <Button
              variant="ghost"
              title={fieldText(field, entry)}
              onClick={() => {
                setDraft(String(entry?.value ?? ""));
                setEditing(true);
              }}
            >
              {fieldText(field, entry)}
            </Button>
          )}
          {field.type === "bool" && entry?.value != null && (
            <Button size="compact" onClick={() => void save(null)}>
              {t.clear}
            </Button>
          )}
        </div>
      )}
      {error && (
        <div role="alert">
          {error}
          <Button
            onClick={() =>
              void client.invalidateQueries({ queryKey: customizationKey })
            }
          >
            {t.retry}
          </Button>
        </div>
      )}
    </div>
  );
}
export { matchesCustomFilters };
