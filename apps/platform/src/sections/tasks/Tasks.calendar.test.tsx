import { useState } from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import type { Me } from "../../shell/model";
import Tasks from "./Tasks";
vi.mock("../../experience/address", () => ({
  useScreenActive: () => true,
  useScreenAddress: () => "/tasks?view=all&tab=calendar",
}));
vi.mock("../../experience/Motion", () => ({ useMotionDisabled: () => true }));
vi.mock("../../experience/Navigation", () => ({
  useScreenState: (name: string, initial: unknown) =>
    useState(() =>
      name === "month"
        ? "2026-11"
        : typeof initial === "function"
          ? initial(new URLSearchParams("tab=calendar"))
          : initial,
    ),
}));
it("renders calendar endpoint data even when the ordinary list is empty", async () => {
  const get = vi.spyOn(mockApi, "GET").mockImplementation(
    async (path) =>
      ({
        data:
          path === "/v3/tasks/calendar"
            ? {
                month: "2026-11",
                items: [
                  {
                    id: "november",
                    title: "Ноябрьская задача",
                    due_at: "2026-11-15T22:00:00Z",
                    status: "open",
                    can_update: true,
                    role: "head",
                    version: 2,
                  },
                ],
                total: 1,
                next_cursor: null,
              }
            : path === "/v3/tasks/filters"
              ? { people: [], sources: [], assignees: [] }
              : { items: [], total: 0, next_cursor: null },
        response: new Response("{}", { status: 200 }),
      }) as never,
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Tasks
        me={
          {
            roles: ["head"],
            permissions: [],
            prefs: {
              tasks: {
                view: "list",
                scope: "mine",
                status: "active",
                overdue: false,
                source: "",
                assignee_id: "",
              },
            },
          } as unknown as Me
        }
        update={() => {}}
        select={() => {}}
        inspect={() => {}}
        create={() => {}}
      />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("button", { name: "Ноябрьская задача" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("region", { name: "2026-11-16" }).textContent,
  ).toContain("Ноябрьская задача");
  expect(get).toHaveBeenCalledWith(
    "/v3/tasks/calendar",
    expect.objectContaining({
      params: {
        query: expect.objectContaining({ month: "2026-11", scope: "team" }),
      },
    }),
  );
  get.mockRestore();
  client.clear();
});
