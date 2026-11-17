import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { result, ApiError } from "../../shell/model";
import { Button, Input, Select } from "../../ui/primitives";
import { date } from "../../lib/format";
import { detailKey, tasksKey, readFilters } from "./queries";
import type { TaskDetail } from "./model";
import { compactCopy } from "./copy";
import { t1 as t } from "./t1-copy";

type Step = components["schemas"]["TaskApprovalStepInput"];
export const firstStep = (): Step => ({
  order: 1,
  approver_role: "head",
  label: "Проверка",
});
export function ChainSteps({
  steps,
  change,
  taskRole,
}: {
  steps: Step[];
  change: (steps: Step[]) => void;
  taskRole?: string;
}) {
  const people = useQuery({
    queryKey: [...tasksKey, "filters"],
    queryFn: readFilters,
  });
  const roles = taskRole
    ? [...new Set([taskRole, "head", "admin"])]
    : Object.keys(t.roles);
  return (
    <div className="t1-chain-editor">
      {steps.map((step, index) => (
        <fieldset key={index}>
          <legend>
            {t.step} {index + 1}
          </legend>
          <Select
            label={t.person}
            value={
              step.approver_user_id
                ? `user:${step.approver_user_id}`
                : `role:${step.approver_role}`
            }
            options={[
              ...roles.map((role) => ({
                value: `role:${role}`,
                label: t.roles[role] || role,
              })),
              ...(people.data?.people ?? [])
                .filter(
                  (person) =>
                    !!person.subject &&
                    (!taskRole ||
                      person.roles.some((role) => roles.includes(role))),
                )
                .map((person) => ({
                  value: `user:${person.subject}`,
                  label: person.name,
                })),
            ]}
            onChange={(value) =>
              change(
                steps.map((s, i) =>
                  i !== index
                    ? s
                    : {
                        ...s,
                        approver_role: value.startsWith("role:")
                          ? value.slice(5)
                          : null,
                        approver_user_id: value.startsWith("user:")
                          ? value.slice(5)
                          : null,
                      },
                ),
              )
            }
          />
          <Input
            label={`${t.step} ${index + 1}`}
            value={step.label}
            maxLength={150}
            onChange={(event) =>
              change(
                steps.map((s, i) =>
                  i === index ? { ...s, label: event.target.value } : s,
                ),
              )
            }
          />
          {steps.length > 1 && (
            <Button
              type="button"
              onClick={() =>
                change(
                  steps
                    .filter((_, i) => i !== index)
                    .map((s, i) => ({ ...s, order: i + 1 })),
                )
              }
            >
              {t.remove}
            </Button>
          )}
        </fieldset>
      ))}
      <Button
        type="button"
        disabled={steps.length >= 6}
        onClick={() =>
          change([...steps, { ...firstStep(), order: steps.length + 1 }])
        }
      >
        {t.add}
      </Button>
    </div>
  );
}

export function ApprovalChain({ task }: { task: TaskDetail }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false),
    [steps, setSteps] = useState<Step[]>([firstStep()]),
    [template, setTemplate] = useState("manual"),
    [comment, setComment] = useState("");
  const [reason, setReason] = useState(false);
  const mutation = useMutation({
    mutationFn: async (command: {
      step?: string;
      version: number;
      decision?: "approved" | "rejected" | "skipped";
      requestKey: string;
    }) => {
      if (command.step && command.decision)
        return result(
          api.POST("/v3/tasks/{identity}/approval/{step_id}/decision", {
            params: { path: { identity: task.id, step_id: command.step } },
            body: {
              expected_version: command.version,
              request_key: command.requestKey,
              decision: command.decision,
              comment,
            },
          }),
        );
      return result(
        api.POST("/v3/tasks/{identity}/approval", {
          params: { path: { identity: task.id } },
          body: {
            expected_version: task.version,
            request_key: command.requestKey,
            ...(template === "manual" ? { steps } : { template_id: template }),
          },
        }),
      );
    },
    onSuccess: (data) => {
      client.setQueryData(detailKey(task.id), data);
      setEditing(false);
      setComment("");
      setReason(false);
    },
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: tasksKey }),
        client.invalidateQueries({ queryKey: ["platform", "notifications"] }),
      ]),
  });
  const decide = (
    step: NonNullable<TaskDetail["approvals"]>[number],
    decision: "approved" | "rejected" | "skipped",
  ) => {
    if (decision !== "approved" && !comment.trim()) {
      setReason(true);
      return;
    }
    mutation.mutate({
      step: step.id,
      version: step.version,
      decision,
      requestKey: crypto.randomUUID(),
    });
  };
  const chain = task.approvals ?? [],
    latest = Math.max(0, ...chain.map((s) => s.round_no));
  return (
    <section className="t1-approval" aria-label={t.approval}>
      <div className="row-between">
        <h3>{t.approval}</h3>
        <span
          className="p31-chip"
          title={t.states[task.approval_state ?? "none"]}
        >
          {t.states[task.approval_state ?? "none"]}
        </span>
      </div>
      {chain.length > 0 && (
        <ol className="t1-timeline">
          {chain.map((step) => (
            <li key={step.id} data-status={step.status}>
              <span className="p31-avatar" aria-hidden="true">
                {step.approver_name.slice(0, 1)}
              </span>
              <div>
                <strong>{step.label}</strong>
                <div className="muted small">
                  {t.round} {step.round_no} · {step.approver_name}
                  {step.approver_role
                    ? ` · ${t.roles[step.approver_role] || step.approver_role}`
                    : ""}
                </div>
                <div>
                  {t.statuses[step.status]}
                  {step.decided_at && ` · ${date(step.decided_at)}`}
                </div>
                {step.comment && <p className="t1-comment">{step.comment}</p>}
                {step.round_no === latest &&
                  (step.can_decide || step.can_skip) && (
                    <div className="stack">
                      <Input
                        label={t.comment}
                        value={comment}
                        maxLength={4000}
                        onChange={(e) => {
                          setComment(e.target.value);
                          setReason(false);
                        }}
                      />
                      {reason && <p role="alert">{t.reason}</p>}
                      <div className="t1-buttons">
                        {step.can_decide && (
                          <>
                            <Button
                              variant="primary"
                              disabled={mutation.isPending}
                              onClick={() => decide(step, "approved")}
                            >
                              {t.approve}
                            </Button>
                            <Button
                              disabled={mutation.isPending}
                              onClick={() => decide(step, "rejected")}
                            >
                              {t.reject}
                            </Button>
                          </>
                        )}
                        {step.can_skip && (
                          <Button
                            disabled={mutation.isPending}
                            onClick={() => decide(step, "skipped")}
                          >
                            {t.skip}
                          </Button>
                        )}
                      </div>
                    </div>
                  )}
              </div>
            </li>
          ))}
        </ol>
      )}
      {task.can_start_approval && !editing && (
        <Button type="button" onClick={() => setEditing(true)}>
          {task.approval_state === "rejected" ? t.resend : t.send}
        </Button>
      )}
      {editing && (
        <div className="stack">
          <Select
            label={t.template}
            value={template}
            onChange={setTemplate}
            options={[
              { value: "manual", label: t.manual },
              ...(task.approval_templates ?? []).map((v) => ({
                value: v.id,
                label: v.name,
              })),
            ]}
          />
          {template === "manual" && (
            <ChainSteps steps={steps} change={setSteps} taskRole={task.role} />
          )}
          <div className="t1-buttons">
            <Button
              variant="primary"
              disabled={
                mutation.isPending || steps.some((s) => !s.label.trim())
              }
              onClick={() =>
                mutation.mutate({
                  version: task.version,
                  requestKey: crypto.randomUUID(),
                })
              }
            >
              {t.send}
            </Button>
            <Button
              disabled={mutation.isPending}
              onClick={() => setEditing(false)}
            >
              {t.cancel}
            </Button>
          </div>
        </div>
      )}
      {mutation.error && (
        <p role="alert">
          {mutation.error instanceof ApiError && mutation.error.status === 409
            ? compactCopy.conflict
            : compactCopy.failed}
        </p>
      )}
    </section>
  );
}
