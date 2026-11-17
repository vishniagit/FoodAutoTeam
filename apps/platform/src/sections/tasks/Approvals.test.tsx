import { afterEach, expect, it, vi } from "vitest";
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
import Approvals from "./Approvals";
import { tt as t } from "./tools-copy";
const item = {
  id: "one",
  title: "Проверка",
  description: "",
  version: 7,
  status: "pending",
  effective_status: "pending",
  requester: "author",
  pending_roles: ["head"],
  created_at: "2030-01-01T00:00:00Z",
  decisions: [],
};
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
function view(canDecide: boolean) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  (vi.spyOn(mockApi, "GET") as unknown as import("vitest").Mock).mockResolvedValue({
    data: {
      items: [{ ...item, can_decide: canDecide }],
      can_create: false,
      routes: [],
    },
    response: new Response("{}"),
  });
  render(
    <QueryClientProvider client={client}>
      <Approvals />
    </QueryClientProvider>,
  );
  return client;
}
it("hides decisions when the core denies access", async () => {
  const client = view(false);
  await screen.findByText(item.title);
  expect(screen.queryByRole("button", { name: t.decide })).toBeNull();
  client.clear();
});
it("requires a return comment and sends the displayed CAS version", async () => {
  const post = vi
    .spyOn(mockApi, "POST")
    .mockResolvedValue({
      data: { ...item, status: "returned", can_decide: false },
      response: new Response("{}"),
    });
  const client = view(true);
  fireEvent.click(await screen.findByRole("button", { name: t.decide }));
  const hidden = screen.getByRole("dialog").querySelector("select")!;
  fireEvent.change(hidden, { target: { value: "return" } });
  const button = screen.getByRole("button", {
    name: t.return,
  }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText(t.comment), {
    target: { value: "Нужно уточнить состав" },
  });
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith(
      "/v3/tasks/tools/approvals/{identity}/decision",
      {
        params: { path: { identity: "one" } },
        body: {
          decision: "return",
          comment: "Нужно уточнить состав",
          version: 7,
          role: null,
        },
      },
    ),
  );
  client.clear();
});
