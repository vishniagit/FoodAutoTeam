import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import type { components } from "../../api/schema";
import { Button, Input, Checkbox } from "../../ui/primitives";
import { QueryState } from "../../shell/Screens";
import { ChainSteps, firstStep } from "./ApprovalChain";
import { tasksKey } from "./queries";
import { t1 as t } from "./t1-copy";
import { compactCopy } from "./copy";
type Template = components["schemas"]["TaskApprovalTemplateView"];
export default function ApprovalTemplates() {
  const client = useQueryClient(),
    [editing, setEditing] = useState<Partial<Template>>();
  const query = useQuery({
    queryKey: [...tasksKey, "approval-templates"],
    queryFn: () => result(api.GET("/v3/tasks/approval-templates")),
  });
  const mutation = useMutation({
    mutationFn: async () => {
      const body = {
        name: editing!.name!,
        steps: editing!.steps!,
        active: editing!.active ?? true,
      };
      return editing?.id
        ? result(
            api.PATCH("/v3/tasks/approval-templates", {
              body: {
                ...body,
                id: editing.id,
                expected_version: editing.version!,
              },
            }),
          )
        : result(api.POST("/v3/tasks/approval-templates", { body }));
    },
    onSuccess: () => setEditing(undefined),
    onSettled: () => client.invalidateQueries({ queryKey: tasksKey }),
  });
  return (
    <section className="stack" aria-label={t.templates}>
      <div className="row-between">
        <h2>{t.templates}</h2>
        <Button
          onClick={() =>
            setEditing({ name: "", steps: [firstStep()], active: true })
          }
        >
          {t.create}
        </Button>
      </div>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data?.length === 0 && <p>{t.empty}</p>}
      {query.data?.map((row) => (
        <div className="row-between" key={row.id}>
          <span>
            {row.name} · {row.steps.length} · {row.active ? t.active : t.cancel}
          </span>
          <Button onClick={() => setEditing(row)}>{t.edit}</Button>
        </div>
      ))}
      {editing && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate();
          }}
        >
          <Input
            label={t.name}
            value={editing.name}
            required
            maxLength={150}
            onChange={(e) => setEditing({ ...editing, name: e.target.value })}
          />
          <ChainSteps
            steps={editing.steps!}
            change={(steps) => setEditing({ ...editing, steps })}
          />
          <Checkbox
            label={t.active}
            checked={editing.active ?? true}
            onChange={(active) => setEditing({ ...editing, active })}
          />
          <div className="t1-buttons">
            <Button
              type="submit"
              disabled={
                mutation.isPending ||
                !editing.name?.trim() ||
                editing.steps?.some((s) => !s.label.trim())
              }
            >
              {t.save}
            </Button>
            <Button type="button" onClick={() => setEditing(undefined)}>
              {t.cancel}
            </Button>
          </div>
          {mutation.error && <p role="alert">{compactCopy.failed}</p>}
        </form>
      )}
    </section>
  );
}
