import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Auth } from "./Auth";
import { api } from "../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import { shell as s } from "../i18n/shell";
vi.mock("../api/client", () => ({ api: { POST: vi.fn(), GET: vi.fn() } }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  history.replaceState(null, "", "/");
});
it("accepts the fragment invitation under StrictMode, removes it from history and never stores credentials", async () => {
  history.replaceState(null, "", "/login#setup=synthetic-invitation-token");
  vi.mocked(mockApi.POST).mockResolvedValue({
    data: { ok: true },
    response: new Response("{}", { status: 200 }),
  });
  vi.mocked(mockApi.GET).mockResolvedValue({
    data: {
      id: "person",
      tenant_id: "test",
      name: null,
      roles: ["designer"],
      permissions: [],
      sections: [],
      domain_roles: {},
      available_roles: {},
      prefs: {
        theme: "light",
        accent: "green",
        density: "comfort",
        direction: "a",
        collapsed: false,
        reduced_motion: false,
      },
    },
    response: new Response("{}", { status: 200 }),
  });
  const done = vi.fn();
  render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <Auth mode="setup" onDone={done} />
      </QueryClientProvider>
    </StrictMode>,
  );
  expect(location.hash).toBe("");
  await userEvent.type(
    screen.getByLabelText(s.newPassword),
    "synthetic-new-password",
  );
  await userEvent.click(screen.getByRole("button", { name: s.accept }));
  await waitFor(() => expect(done).toHaveBeenCalledOnce());
  expect(api.POST).toHaveBeenCalledWith("/v3/auth/accept-invite", {
    body: {
      token: "synthetic-invitation-token",
      password: "synthetic-new-password",
    },
  });
  expect(Object.values(localStorage).join("")).not.toContain(
    "synthetic-invitation-token",
  );
});
