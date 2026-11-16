import { useState } from "react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Dialog } from "../../ui/overlays";
import { Button, Select } from "../../ui/primitives";
import { Failure } from "../../ui/Operations";
import { useTaskInteractions } from "./interactions";
import { f3 as t } from "../autopilot/f3-copy";
export default function AssignOverdue() {
  const actions = useTaskInteractions();
  const [open, setOpen] = useState(false),
    [person, setPerson] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>(null);
  if (!actions.me?.permissions.includes("team.write")) return null;
  return (
    <>
      <Button className="p3-assign-overdue" onClick={() => setOpen(true)}>{t.assignOverdue}</Button>
      <Dialog
        open={open}
        onOpenChange={(v) => {
          if (!busy) setOpen(v);
        }}
        title={t.assignOverdue}
        description={t.assignHint}
      >
        <Select
          label={t.assignOverdue}
          value={person}
          onChange={setPerson}
          options={(actions.people.data?.items ?? [])
            .filter((p) => p.active && p.linked)
            .map((p) => ({ value: p.id, label: p.name }))}
        />
        <Failure error={error} />
        <Button
          disabled={busy || !person}
          onClick={() => {
            setBusy(true);
            setError(null);
            void result(
              api.POST("/v3/interaction/assign-overdue", {
                body: { assignee_id: person },
              }),
            )
              .then((receipt) => {
                actions.offerUndo([receipt]);
                setOpen(false);
              })
              .catch(setError)
              .finally(async () => {
                setBusy(false);
                await actions.refresh();
              });
          }}
        >
          {t.confirm}
        </Button>
      </Dialog>
    </>
  );
}
