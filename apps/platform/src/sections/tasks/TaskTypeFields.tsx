import { K10Failure } from "../automation/Failure";
import { Select } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import { useCompanyTypes, useTaskStage } from "../automation/data";
import { k10 as t } from "../automation/copy";
import type { TaskDetail } from "./model";
import "../automation/k10.css";

export function TaskTypeFields({ task }: { task: TaskDetail }) {
  const types = useCompanyTypes(true),
    stage = useTaskStage();
  const type = types.data?.items.find((type) => type.code === task.type_code);
  const editable =
    !!task.can_update && !["done", "cancelled"].includes(task.status);
  return (
    <section className="k10-values" aria-label={t.type}>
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
    </section>
  );
}
