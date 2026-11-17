import { expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import TaskRules from "./TaskRules";
import { f3 } from "./f3-copy";
import { tt as t } from "../tasks/tools-copy";
it("trial never submits the rule configuration form", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const get = (
    vi.spyOn(mockApi, "GET") as unknown as import("vitest").Mock
  ).mockResolvedValue({
    data: {
      items: [
        {
          code: "S6",
          name: "Низкая оценка",
          role: "marketplace_manager",
          role_name: "Менеджер",
          version: 3,
          mode: "active",
          config: { rating: 3 },
          assignee_id: "manager",
          days: 1,
          created: 0,
          last_run_at: null,
          open: 0,
          overdue: 0,
          unassigned: 0,
          high: 0,
          closed: 0,
          mass: 0,
          held: 0,
          hints: [],
        },
      ],
      people: [
        { value: "manager", label: "Мария", roles: ["marketplace_manager"] },
      ],
      can_configure: true,
    },
    response: new Response("{}"),
  });
  const post = vi.spyOn(mockApi, "POST").mockResolvedValue({
    data: {
      items: [],
      changes: [],
      result: {},
      projected: false,
      signals: 0,
      held: 0,
      mode: "active",
      external_requests: 0,
    },
    response: new Response("{}"),
  });
  const put = vi.spyOn(mockApi, "PUT");
  render(
    <QueryClientProvider client={client}>
      <TaskRules />
    </QueryClientProvider>,
  );
  await screen.findByText("Мария");
  fireEvent.click(await screen.findByRole("button", { name: t.edit }));
  fireEvent.click(screen.getByRole("button", { name: t.trial }));
  await waitFor(() => expect(post).toHaveBeenCalledOnce());
  expect(put).not.toHaveBeenCalled();
  await screen.findByText(f3.noEffects);
  cleanup();
  get.mockRestore();
  post.mockRestore();
  put.mockRestore();
  client.clear();
});
