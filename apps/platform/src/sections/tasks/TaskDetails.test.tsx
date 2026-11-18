import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<
  "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  (...args: unknown[]) => Promise<unknown>
>;
import TaskDetails from "./TaskDetails";
import { detailKey } from "./queries";
import type { TaskDetail } from "./model";
it("keeps a native checkbox checked during the request and restores it on rejection", async () => {
  const task: TaskDetail = {
    subtask_total: 0,
    subtask_done: 0,
    id: "one",
    approval_state: "none",
    approval_current: 0,
    approval_total: 0,
    can_start_approval: false,
    title: "Проверить карточку",
    status: "open",
    priority: "normal",
    role: "head",
    source: "manual",
    source_name: "Вручную",
    role_name: "Руководитель",
    due_at: "2026-11-16T15:00:00Z",
    created_at: "2026-11-15T12:00:00Z",
    assignee_id: null,
    assignee_name: null,
    version: 1,
    labels: [],
    comment_count: 0,
    can_complete: false,
    can_update: true,
    product: null,
    href: null,
    bucket: "today",
    allowed_transitions: [],
    checklist: [{ key: "step", label: "Проверить фото", done: false }],
    checklist_fixed: false,
    history: [],
    comments: [],
    object_ref: null,
    description: null,
    description_reason: "Описание не задано",
  };
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  client.setQueryData(detailKey("one"), task);
  let reject: ((reason: Error) => void) | undefined;
  const patch = vi.spyOn(mockApi, "POST").mockImplementation(
    () =>
      new Promise((_, fail) => {
        reject = fail;
      }),
  );
  const get = vi.spyOn(mockApi, "GET").mockImplementation(
    async (path) =>
      ({
        data:
          path === "/v3/task-types/company" || path === "/v3/custom-fields"
            ? { items: [] }
            : path === "/v3/custom-fields/values"
              ? { items: { one: {} } }
              : path === "/v3/files/{object_type}/{object_id}"
                ? {
                    object_version: 1,
                    can_upload: false,
                    max_bytes: 5242880,
                    types: {},
                    attachments: [],
                  }
                : task,
        response: new Response("{}", { status: 200 }),
      }) as never,
  );
  render(
    <QueryClientProvider client={client}>
      <TaskDetails id="one" select={() => {}} />
    </QueryClientProvider>,
  );
  const input = screen.getByRole("checkbox", {
    name: "Проверить фото",
  }) as HTMLInputElement;
  fireEvent.click(input);
  expect(input.checked).toBe(true);
  await waitFor(() => expect(patch).toHaveBeenCalledOnce());
  reject?.(new Error("Rejected version"));
  await waitFor(() => expect(input.checked).toBe(false));
  patch.mockRestore();
  get.mockRestore();
  client.clear();
});
