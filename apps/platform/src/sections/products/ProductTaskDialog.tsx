import { FormSection } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { p } from "./copy";
import { runBulk, type BulkResult } from "../../ui/BulkBar";
import { p24 } from "../../i18n/p24";

export function TaskDialog({
  open,
  close,
  ids,
  setIds,
}: {
  open: boolean;
  close: () => void;
  ids: string[];
  setIds: (ids: string[]) => void;
}) {
  const client = useQueryClient();
  const [title, setTitle] = useState(""),
    [due, setDue] = useState(""),
    [role, setRole] = useState("marketplace_manager");
  const [progress, setProgress] = useState(0),
    [outcome, setOutcome] = useState<BulkResult>();
  useEffect(() => {
    if (open) {
      setOutcome(undefined);
      setProgress(0);
    }
  }, [open]);
  const mutation = useMutation({
    mutationFn: async () => {
      const report = await runBulk(
        ids.map((id) => ({ id })),
        async ({ id }) => {
          await result(
            api.POST("/v3/tasks", {
              body: {
                title,
                due_on: due,
                role,
                sku_id: id,
                priority: "normal",
              },
            }),
          );
        },
        setProgress,
      );
      setOutcome(report);
      setIds(report.failed.map((row) => row.id));
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      if (report.failed.length) toast.error(p.partial);
      else {
        toast.success(p24.result(report.ok.length, 0));
        close();
      }
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v && !mutation.isPending) close();
      }}
      title={p.task}
      description={p.taskHint}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <FormSection>
          <p>
            {p.selected}: {ids.length}
          </p>
          {mutation.isPending && (
            <p role="status">{p24.progress(progress, ids.length)}</p>
          )}
          {outcome && (
            <div role="status">
              {p24.result(outcome.ok.length, outcome.failed.length)}
              <ul>
                {outcome.failed.map((row) => (
                  <li key={row.id}>
                    {row.id}: {row.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Input
            label={p.taskTitle}
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <PeriodPicker
            mode="date"
            label={p.due}
            required
            value={due}
            onChange={setDue}
          />
          <Select
            label={p.role}
            value={role}
            onChange={setRole}
            options={p.roles}
          />
          <Button type="submit" disabled={mutation.isPending || !ids.length}>
            {mutation.isPending ? p.loading : p.task}
          </Button>
        </FormSection>
      </form>
    </Dialog>
  );
}
