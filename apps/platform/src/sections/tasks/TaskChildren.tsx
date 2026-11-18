import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import type { SearchItem } from "../../shell/model";
import { detailKey, readTask } from "./queries";
import { taskRef, type Task } from "./model";
import { t15 as t } from "./t15-copy";
export function TaskChildren({
  task,
  select,
}: {
  task: Task;
  select: (item: SearchItem) => void;
}) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: detailKey(task.id),
    queryFn: () => readTask(task.id),
    enabled: open,
  });
  return (
    <div className="t15-children">
      <Button
        variant="ghost"
        aria-expanded={open}
        aria-label={`${open ? t.collapse : t.expand}: ${task.title}`}
        onClick={() => setOpen(!open)}
      >
        {t.subtasks} ·{" "}
        {t.progress(task.subtask_done ?? 0, task.subtask_total ?? 0)}
      </Button>
      {open && (
        <>
          <State query={query} />
          <ul>
            {query.data?.subtasks?.map((child) => (
              <li key={child.id}>
                <span aria-hidden="true">
                  {["done", "cancelled"].includes(child.status) ? "✓" : "○"}
                </span>{" "}
                <Button variant="ghost" onClick={() => select(taskRef(child))}>
                  {child.title}
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
