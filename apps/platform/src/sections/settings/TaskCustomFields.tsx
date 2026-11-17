import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import {
  Button,
  EmptyState,
  Input,
  Select,
  Textarea,
} from "../../ui/primitives";
import { State } from "../../ui/Operations";
import { SidePanel } from "../../ui/SidePanel";
import {
  fieldsKey,
  useFields,
  k10Result,
  type Field,
} from "../automation/data";
import { K10Failure } from "../automation/Failure";
import { TaskTypeScope, useTaskScopeLabel } from "./TaskTypeScope";
import { k10 as t } from "../automation/copy";
import "../automation/k10.css";

/** Task-only extension. Q9 owns the rest of the custom-fields settings screen. */
export default function TaskCustomFields({ me }: { me: Me }) {
  const query = useFields("task"),
    scopeLabel = useTaskScopeLabel(),
    client = useQueryClient();
  const [scope, setScope] = useState(""),
    [open, setOpen] = useState(false),
    [label, setLabel] = useState(""),
    [type, setType] = useState<Field["type"]>("text"),
    [options, setOptions] = useState("");
  const writable =
    me.permissions.includes("automation.write") && query.data?.can_configure;
  const save = useMutation({
    mutationFn: () =>
      k10Result(
        api.POST("/v3/custom-fields", {
          body: {
            entity: "task",
            required: false,
            label: label.trim(),
            type,
            scope: scope || null,
            options:
              type === "select"
                ? options
                    .split("\n")
                    .map((s) => s.trim())
                    .filter(Boolean)
                : [],
          },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: fieldsKey });
      setOpen(false);
    },
  });
  return (
    <section className="stack k10-page" aria-label={t.taskFields}>
      <div className="row-between">
        <h2>{t.taskFields}</h2>
        {writable && (
          <Button
            onClick={() => {
              setLabel("");
              setType("text");
              setOptions("");
              save.reset();
              setOpen(true);
            }}
          >
            {t.newField}
          </Button>
        )}
      </div>
      <TaskTypeScope value={scope} change={setScope} />
      <State query={query} />
      {query.data?.items
        .filter((f) => !scope || !f.scope || f.scope === scope)
        .map((field) => (
          <article className="k10-rule" key={field.key}>
            <strong>{field.label}</strong>
            <div className="k10-meta">
              <span>{t.fieldTypes[field.type]}</span>
              <span>
                {t.scope}: {scopeLabel(field.scope)}
              </span>
            </div>
          </article>
        ))}
      {query.data && !query.data.items.length && (
        <EmptyState title={t.emptyFields} reason={t.emptyFieldsReason} />
      )}
      <SidePanel
        open={open && !!writable}
        close={() => {
          if (!save.isPending) setOpen(false);
        }}
        title={t.newField}
        description={t.emptyFieldsReason}
      >
        <form
          className="k10-editor"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Input
            label={t.fieldLabel}
            required
            maxLength={80}
            value={label}
            onChange={(e) => setLabel(e.target.value)}
          />
          <TaskTypeScope
            value={scope}
            change={setScope}
            disabled={save.isPending}
          />
          <Select
            label={t.fieldType}
            value={type}
            onChange={(v) => setType(v as Field["type"])}
            options={Object.entries(t.fieldTypes).map(([value, label]) => ({
              value,
              label,
            }))}
          />
          {type === "select" && (
            <Textarea
              label={t.options}
              value={options}
              onChange={(e) => setOptions(e.target.value)}
              required
            />
          )}
          <K10Failure error={save.error} />
          <Button type="submit" disabled={save.isPending || !label.trim()}>
            {t.save}
          </Button>
        </form>
      </SidePanel>
    </section>
  );
}
