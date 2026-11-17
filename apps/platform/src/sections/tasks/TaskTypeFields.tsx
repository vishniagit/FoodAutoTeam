import { k10Result } from "../automation/data";
import { K10Failure } from "../automation/Failure";
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Select } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import {
  useCompanyTypes,
  useFields,
  fieldsForType,
  useTaskStage,
  fieldsKey,
  type FieldValues,
  type Field,
} from "../automation/data";
import { FieldValueInput } from "../automation/FieldValueInput";
import { k10 as t } from "../automation/copy";
import type { TaskDetail } from "./model";
import "../automation/k10.css";

export function TaskTypeFields({ task }: { task: TaskDetail }) {
  const types = useCompanyTypes(true),
    fields = useFields("task"),
    stage = useTaskStage();
  const type = types.data?.items.find((type) => type.code === task.type_code);
  const values = useQuery({
    queryKey: [...fieldsKey, "values", "task", task.id],
    queryFn: async (): Promise<{ items: Record<string, FieldValues> }> =>
      k10Result<{ items: Record<string, FieldValues> }>(
        api.GET("/v3/custom-fields/values", {
          params: { query: { entity: "task", ids: task.id } },
        }),
      ),
  });
  const editable =
    !!task.can_update && !["done", "cancelled"].includes(task.status);
  const visibleFields = fieldsForType(fields.data?.items ?? [], task.type_code);
  return (
    <section className="k10-values" aria-label={t.taskFields}>
      {type && (
        <>
          <span className="k10-chip" title={type.name}>
            {type.name}
          </span>
          {!!type.stages.length && (
            <Select
              label={t.stage}
              value={task.stage || "__empty__"}
              options={[
                { value: "__empty__", label: t.noStage },
                ...new Set([
                  ...(task.stage ? [task.stage] : []),
                  ...type.stages,
                ]),
              ].map((v) =>
                typeof v === "string" ? { value: v, label: v } : v,
              )}
              disabled={!editable || stage.isPending || !type.active}
              onChange={(v) =>
                stage.mutate({ task, stage: v === "__empty__" ? null : v })
              }
            />
          )}
        </>
      )}
      <K10Failure error={stage.error} />
      <State query={types} />
      <State query={fields} />
      <State query={values} />
      {!!visibleFields.length && <h3>{t.fields}</h3>}
      {values.data &&
        visibleFields.map((field) => (
          <TaskField
            key={`${field.key}:${values.data.items[task.id]?.[field.key]?.version ?? 0}`}
            task={task}
            field={field}
            initial={values.data.items[task.id]?.[field.key]}
            editable={editable}
          />
        ))}
    </section>
  );
}
function TaskField({
  task,
  field,
  initial,
  editable,
}: {
  task: TaskDetail;
  field: Field;
  initial?: FieldValues[string];
  editable: boolean;
}) {
  const [value, setValue] = useState<string | boolean | null>(
      initial?.value ?? null,
    ),
    [dirty, setDirty] = useState(false);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      k10Result(
        api.PUT("/v3/custom-fields/values/{entity}/{object_id}", {
          params: { path: { entity: "task", object_id: task.id } },
          body: {
            values: { [field.key]: value },
            versions: { [field.key]: initial?.version ?? 0 },
          },
        }),
      ),
    onSuccess: () => {
      setDirty(false);
      return client.invalidateQueries({
        queryKey: [...fieldsKey, "values", "task", task.id],
      });
    },
  });
  return (
    <div className="stack">
      <FieldValueInput
        field={field}
        label={field.label}
        value={value}
        disabled={!editable || save.isPending}
        change={(next) => {
          setValue(next);
          setDirty(true);
        }}
      />
      {editable && (
        <div className="k10-actions">
          {dirty && (
            <Button
              disabled={save.isPending}
              onClick={() => save.mutate()}
              aria-label={`${t.save}: ${field.label}`}
            >
              {t.save}
            </Button>
          )}
          {value != null && (
            <Button
              disabled={save.isPending}
              onClick={() => {
                setValue(null);
                setDirty(true);
              }}
              aria-label={`${t.clear}: ${field.label}`}
            >
              {t.clear}
            </Button>
          )}
        </div>
      )}
      <K10Failure error={save.error} />
    </div>
  );
}
