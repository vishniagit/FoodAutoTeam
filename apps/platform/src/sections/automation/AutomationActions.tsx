import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { FieldValueInput } from "./FieldValueInput";
import { k10 as t } from "./copy";
import { useCompanyTypes, type Field, type Choice } from "./data";
import {
  newAction,
  type Action,
  type Catalog,
  type TriggerField,
} from "./model";
import { typeDefaults } from "./data";
import { State } from "../../ui/Operations";

function TemplateInput({
  label,
  value,
  change,
  fields,
  max,
}: {
  label: string;
  value: string;
  change: (v: string) => void;
  fields: TriggerField[];
  max: number;
}) {
  return (
    <div className="stack">
      <Input
        label={label}
        value={value}
        maxLength={max}
        required
        onChange={(e) => change(e.target.value)}
      />
      <div className="k10-actions" role="group" aria-label={t.insert}>
        {fields.map((field) => (
          <Button
            type="button"
            size="compact"
            key={field.id}
            title={`${t.insert}: ${field.label}`}
            onClick={() => change((value + `{${field.id}}`).slice(0, max))}
          >
            {field.label}
          </Button>
        ))}
      </div>
    </div>
  );
}
export function AutomationActions({
  actions,
  change,
  catalog,
  fields,
  eventFields,
  entityAllowed,
}: {
  actions: Action[];
  change: (actions: Action[]) => void;
  catalog: Catalog;
  fields: Field[];
  eventFields: TriggerField[];
  entityAllowed: boolean;
}) {
  const types = useCompanyTypes();
  function patch(index: number, next: Action) {
    change(actions.map((a, i) => (i === index ? next : a)));
  }
  return (
    <div className="stack">
      <State query={types} />
      {actions.map((action, i) => (
        <fieldset key={i}>
          <legend>
            {t.action} {i + 1}
          </legend>
          <div className="stack">
            <Select
              label={`${t.action} ${i + 1}`}
              value={action.type}
              options={catalog.actions
                .filter((a) => entityAllowed || a.id !== "set_field")
                .map((a) => ({ value: a.id, label: a.label }))}
              onChange={(v) =>
                patch(
                  i,
                  newAction(v as Action["type"], catalog.roles[0]?.id ?? ""),
                )
              }
            />
            {action.type === "create_task" ? (
              <>
                <TemplateInput
                  label={t.title}
                  value={action.title ?? ""}
                  max={200}
                  fields={eventFields}
                  change={(title) => patch(i, { ...action, title })}
                />
                <Select
                  label={t.type}
                  value={action.type_code ?? "none"}
                  options={[
                    { value: "none", label: t.noType },
                    ...(types.data?.items ?? []).map((type) => ({
                      value: type.code,
                      label: type.name,
                    })),
                  ]}
                  onChange={(code) => {
                    const type = types.data?.items.find(
                      (type) => type.code === code,
                    );
                    const defaults = typeDefaults(type);
                    patch(i, {
                      ...action,
                      type_code: type?.code ?? null,
                      role: type?.role ?? action.role,
                      priority: defaults.priority,
                      due_days: type?.due_days == null ? null : type.due_days,
                    });
                  }}
                />
                <Select
                  label={t.role}
                  value={action.role ?? ""}
                  options={catalog.roles.map((r) => ({
                    value: r.id,
                    label: r.label,
                  }))}
                  onChange={(role) => patch(i, { ...action, role })}
                />
                <Select
                  label={t.priority}
                  value={action.priority ?? "normal"}
                  options={Object.entries(t.priorities).map(
                    ([value, label]) => ({ value, label }),
                  )}
                  onChange={(priority) =>
                    patch(i, {
                      ...action,
                      priority: priority as Action["priority"],
                    })
                  }
                />
                <Input
                  label={t.dueDays}
                  type="number"
                  min={0}
                  max={60}
                  value={action.due_days ?? ""}
                  onChange={(e) =>
                    patch(i, {
                      ...action,
                      due_days:
                        e.target.value === "" ? null : Number(e.target.value),
                    })
                  }
                />
              </>
            ) : action.type === "notify" ? (
              <>
                <RoleChecks
                  roles={[
                    ...catalog.roles,
                    ...(catalog.event_role &&
                    eventFields.some((f) => f.id === "role")
                      ? [catalog.event_role]
                      : []),
                  ]}
                  selected={action.roles ?? []}
                  change={(roles) => patch(i, { ...action, roles })}
                />
                <TemplateInput
                  label={t.text}
                  value={action.text ?? ""}
                  max={250}
                  fields={eventFields}
                  change={(text) => patch(i, { ...action, text })}
                />
              </>
            ) : (
              <>
                {!entityAllowed ? (
                  <p>{t.unavailableFields}</p>
                ) : !fields.length ? (
                  <p>{t.noFields}</p>
                ) : (
                  <Select
                    label={t.field}
                    value={action.field_key || "none"}
                    options={[
                      { value: "none", label: t.chooseField },
                      ...fields.map((f) => ({ value: f.key, label: f.label })),
                    ]}
                    onChange={(field_key) =>
                      patch(i, {
                        type: "set_field",
                        field_key: field_key === "none" ? "" : field_key,
                        value:
                          fields.find((f) => f.key === field_key)?.type ===
                          "bool"
                            ? false
                            : null,
                      })
                    }
                  />
                )}
                {fields.find((f) => f.key === action.field_key) && (
                  <FieldValueInput
                    field={fields.find((f) => f.key === action.field_key)!}
                    value={action.value}
                    change={(value) => patch(i, { ...action, value })}
                  />
                )}
              </>
            )}
            <Button
              type="button"
              onClick={() => change(actions.filter((_, n) => n !== i))}
            >
              {t.remove}: {t.action} {i + 1}
            </Button>
          </div>
        </fieldset>
      ))}
      <Button
        type="button"
        disabled={actions.length >= 5}
        onClick={() =>
          change([
            ...actions,
            newAction("create_task", catalog.roles[0]?.id ?? ""),
          ])
        }
      >
        {t.addAction}
      </Button>
    </div>
  );
}
function RoleChecks({
  roles,
  selected,
  change,
}: {
  roles: Choice[];
  selected: string[];
  change: (roles: string[]) => void;
}) {
  return (
    <fieldset>
      <legend>{t.recipients}</legend>
      <div className="stack">
        {roles.map((r) => (
          <label className="k10-actions" key={r.id}>
            <Checkbox
              label={r.label}
              checked={selected.includes(r.id)}
              onChange={(checked) =>
                change(
                  checked
                    ? [...selected, r.id]
                    : selected.filter((v) => v !== r.id),
                )
              }
            />
            {r.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
