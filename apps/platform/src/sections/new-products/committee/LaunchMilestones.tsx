import { useId, useState, type FormEvent } from "react";
import { api } from "../../../api/client";
import { ak3 as t } from "../../../i18n/ak3";
import { Button, ButtonGroup, Input, PageHeader, Select } from "../../../ui/primitives";
import { result } from "../request";
import { ticket, type Schema } from "./model";
import { SaveStatus, useCommitteeMutation } from "./shared";
import { type Plan, type Milestone, named } from "./Launch";

export function MilestoneEditor({
  plan,
  row,
  close,
}: {
  plan: Plan;
  row: Milestone;
  close: () => void;
}) {
  const [due, setDue] = useState(row.due_on ?? "");
  const [status, setStatus] = useState(
    row.status as NonNullable<Schema["LaunchMilestoneEdit"]["status"]>,
  );
  const [reason, setReason] = useState("");
  const form = useId();
  const permitted = Object.keys(t.statuses).filter(
    (value) =>
      value !== "done" ||
      (!["sku", "purchase"].includes(row.kind) &&
        !row.kind.startsWith("review_")),
  );
  const save = useCommitteeMutation(
    () =>
      result(
        api.PATCH(
          "/v3/assortment-committee/launches/{identity}/milestones/{kind}",
          {
            params: { path: { identity: plan.id, kind: row.kind } },
            body: {
              ...ticket(row.version),
              ...(due !== (row.due_on ?? "") ? { due_on: due || null } : {}),
              ...(status !== row.status ? { status } : {}),
              reason,
            },
          },
        ),
      ),
    close,
  );
  return (
    <div className="ak3-editor stack">
      <PageHeader
        level={2}
        title={row.label}
        subtitle=""
        action={
          <ButtonGroup>
            <Button onClick={close}>{t.cancel}</Button>
            <Button
              variant="primary"
              type="submit"
              form={form}
              disabled={
                save.isPending ||
                !reason.trim() ||
                (status === row.status && due === (row.due_on ?? ""))
              }
            >
              {t.save}
            </Button>
          </ButtonGroup>
        }
      />
      <form
        id={form}
        className="ak12-form"
        onSubmit={submit(() => save.mutate())}
      >
        <div className="ak3-fields">
          <Input
            type="date"
            label={t.deadline}
            value={due}
            onChange={(event) => setDue(event.target.value)}
          />
          <Select
            label={t.status}
            value={status}
            onChange={(value) => setStatus(value as typeof status)}
            options={permitted.map((value) => ({
              value,
              label: named(t.statuses, value),
            }))}
          />
        </div>
        <Input
          label={t.reason}
          value={reason}
          required
          maxLength={2000}
          onChange={(event) => setReason(event.target.value)}
        />
      </form>
      <SaveStatus mutation={save} />
    </div>
  );
}

export const submit = (mutate: () => void) => (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  mutate();
};
