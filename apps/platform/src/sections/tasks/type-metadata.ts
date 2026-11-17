import { useQueries, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { detailKey } from "./queries";
import type { Task, TaskDetail } from "./model";

// T10's list serializer currently omits type_code/stage. Use the detail endpoint
// until that contract is corrected. Share detail caches, cancel obsolete work,
// and keep no more than four fallback reads in flight across mounted screens.
let running = 0;
const waiting: (() => void)[] = [];
async function limited<T>(signal: AbortSignal, read: () => Promise<T>) {
  await new Promise<void>((resolve, reject) => {
    const cancel = () => {
      const index = waiting.indexOf(start);
      if (index >= 0) waiting.splice(index, 1);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const start = () => {
      signal.removeEventListener("abort", cancel);
      running++;
      resolve();
    };
    if (signal.aborted) cancel();
    else if (running < 4) start();
    else {
      waiting.push(start);
      signal.addEventListener("abort", cancel, { once: true });
    }
  });
  try {
    signal.throwIfAborted();
    return await read();
  } finally {
    running--;
    waiting.shift()?.();
  }
}
export function useTaskTypeMetadata(items: Task[], enabled: boolean) {
  const client = useQueryClient();
  const reads = useQueries({
    queries: items.map((task) => ({
      queryKey: ["platform", "task-type-metadata", task.id, task.version],
      enabled: enabled && task.type_code == null,
      staleTime: Infinity,
      queryFn: ({ signal }: { signal: AbortSignal }) => {
        const cached = client.getQueryData<TaskDetail>(detailKey(task.id));
        if (cached?.version === task.version) return Promise.resolve(cached);
        return limited(signal, () =>
          result(
            api.GET("/v3/tasks/{identity}", {
              params: { path: { identity: task.id } },
              signal,
            }),
          ),
        );
      },
    })),
  });
  return {
    items: items.map((task, index) => {
      const detail = reads[index].data;
      return detail && task.type_code == null
        ? { ...task, type_code: detail.type_code, stage: detail.stage }
        : task;
    }),
    pending:
      enabled &&
      reads.some((read) => read.isPending && read.fetchStatus !== "idle"),
    error: reads.find((read) => read.error)?.error,
  };
}
