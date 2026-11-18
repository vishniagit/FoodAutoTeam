import { taskResult, TaskError } from "./t15-api";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { undoToast } from "../../ui/UndoToast";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ApiError, result } from "../../shell/model";
import { p3 as t } from "../../i18n/p3";
import {
  moveBoard,
  type Board,
  type TaskDetail,
  type TaskStatus,
} from "./model";
export const tasksKey = ["platform", "tasks"] as const;
export const detailKey = (id: string) => [...tasksKey, "detail", id];
export const readTask = (id: string) =>
  result(
    api.GET("/v3/tasks/{identity}", { params: { path: { identity: id } } }),
  );
export const readFilters = () => result(api.GET("/v3/tasks/filters"));
export function useTaskMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: components["schemas"]["TaskPatch"];
    }) =>
      taskResult(
        api.POST("/v3/interaction/tasks/{identity}", {
          params: { path: { identity: id } },
          body,
        }),
      ).then((receipt) => {
        if (receipt.undo_id && receipt.undo_until)
          undoToast(async () => {
            await result(
              api.POST("/v3/interaction/undo/{receipt_id}", {
                params: { path: { receipt_id: receipt.undo_id! } },
              }),
            );
            await client.invalidateQueries({ queryKey: tasksKey });
            await client.invalidateQueries({ queryKey: ["platform", "myday"] });
          }, Date.parse(receipt.undo_until));
        return receipt.item;
      }),
    onMutate: ({ id, body }) => {
      const cancelled = client.cancelQueries(
        { queryKey: tasksKey },
        { revert: false },
      );
      const previous = client.getQueriesData({ queryKey: tasksKey });
      if (body.status) {
        client.setQueriesData<Board>(
          { queryKey: [...tasksKey, "board"] },
          (data) =>
            data ? moveBoard(data, id, body.status as TaskStatus) : data,
        );
      }
      client.setQueryData<TaskDetail>(detailKey(id), (data) =>
        data
          ? {
              ...data,
              ...(body.status ? { status: body.status } : {}),
              ...(body.checklist ? { checklist: body.checklist } : {}),
            }
          : data,
      );
      return cancelled.then(() => previous);
    },
    onError: (error, _, previous) => {
      for (const [key, value] of previous || [])
        client.setQueryData(key, value);
      toast.error(
        error instanceof TaskError
          ? error.message
          : error instanceof ApiError && error.status === 409
            ? t.conflict
            : t.failed,
      );
    },
    onSuccess: (data) => {
      client.setQueryData(detailKey(data.id), data);
    },
    onSettled: () => {
      void Promise.all([
        client.invalidateQueries({ queryKey: tasksKey }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
        client.invalidateQueries({ queryKey: ["platform", "search"] }),
      ]);
    },
  });
}
