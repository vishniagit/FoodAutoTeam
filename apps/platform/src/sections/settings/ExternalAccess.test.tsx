import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import ExternalAccess from "./ExternalAccess";
import PushSettings from "./PushSettings";
import { externalAccess as t, webPush as p } from "../../i18n/terms";

const api = vi.hoisted(() => ({
  GET: vi.fn(),
  POST: vi.fn(),
  DELETE: vi.fn(),
  PATCH: vi.fn(),
  PUT: vi.fn(),
}));
vi.mock("../../api/client", () => ({ api }));

const response = <T,>(data: T) => ({ data, response: new Response() });

function show(node: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{node}</QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

it("issues a scoped token, displays an IMPORTDATA formula once and revokes after confirmation", async () => {
  const user = userEvent.setup();
  const token = {
    id: "one",
    name: "Подключение BI",
    prefix: "abcdef",
    scopes: ["tasks"],
    expires_at: "2099-12-01T12:00:00Z",
    revoked_at: null,
    last_used_at: null,
    created_at: "2026-12-01T12:00:00Z",
  };
  let saved: unknown[] = [];
  api.GET.mockImplementation(async (path) =>
    response(path.endsWith("api-tokens") ? saved : []),
  );
  api.POST.mockImplementation(async () => {
    saved = [token];
    return response({ ...token, token: "sk_ro_test-secret" });
  });
  api.DELETE.mockImplementation(async () => {
    const revoked = { ...token, revoked_at: "2026-12-01T12:10:00Z" };
    saved = [revoked];
    return response(revoked);
  });

  show(<ExternalAccess permissions={["tasks.read"]} />);
  expect(screen.queryByRole("checkbox", { name: t.scope.finance })).toBeNull();
  await user.type(screen.getAllByLabelText(t.name)[0], token.name);
  await user.click(screen.getByRole("checkbox", { name: t.scope.tasks }));
  await user.click(screen.getByRole("button", { name: t.issue }));
  const formula = await screen.findByLabelText<HTMLInputElement>(t.formula);
  expect(formula.value).toBe(
    '=IMPORTDATA("https://platform.slimteam.ru/api/v3/export/tasks.csv?token=sk_ro_test-secret")',
  );
  await user.click(screen.getByRole("button", { name: t.closeSecret }));
  expect(screen.queryByLabelText(t.tokenValue)).toBeNull();
  await user.click(await screen.findByRole("button", { name: t.revoke }));
  await user.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: t.revoke }),
  );
  expect(await screen.findByText(t.revoked)).toBeTruthy();
  expect(api.POST).toHaveBeenCalledWith("/v3/settings/api-tokens", {
    body: { name: token.name, scopes: ["tasks"], days: 90 },
  });
  expect(api.DELETE).toHaveBeenCalledOnce();
});

it("adds a webhook, hides the one-time signing secret and displays the test delivery", async () => {
  const user = userEvent.setup();
  const hook = {
    id: "hook",
    name: "Приёмник",
    url: "https://receiver.example/hook",
    events: ["task.created"],
    enabled: true,
  };
  const entry = {
    id: "del",
    webhook_id: hook.id,
    event: "webhook.test",
    status: "delivered",
    attempts: 1,
    code: 204,
  };
  let hooks: unknown[] = [];
  api.GET.mockImplementation(async (path) =>
    response(
      path.endsWith("webhooks")
        ? hooks
        : path.endsWith("deliveries")
          ? [entry]
          : [],
    ),
  );
  api.POST.mockImplementation(async (path) => {
    if (path.endsWith("test")) return response(entry);
    hooks = [hook];
    return response({ ...hook, secret: "signing-secret" });
  });

  show(<ExternalAccess permissions={[]} />);
  await user.type(screen.getAllByLabelText(t.name)[1], hook.name);
  await user.type(screen.getByLabelText(t.webhookUrl), hook.url);
  await user.click(
    screen.getByRole("checkbox", { name: t.webhookEvent["task.created"] }),
  );
  await user.click(screen.getByRole("button", { name: t.webhookAdd }));
  expect(
    (await screen.findByLabelText<HTMLInputElement>(t.webhookSecret)).value,
  ).toBe("signing-secret");
  await user.click(screen.getByRole("button", { name: t.closeSecret }));
  expect(screen.queryByLabelText(t.webhookSecret)).toBeNull();
  await user.click(await screen.findByRole("button", { name: t.webhookTest }));
  expect(await screen.findByText(t.httpStatus(204))).toBeTruthy();
});

const prefs = { quiet_enabled: true, quiet_start: 1320, quiet_end: 480 };

it("explains push without VAPID configuration", async () => {
  api.GET.mockResolvedValue({
    response: new Response(),
    data: { ...prefs, available: false, public_key: null, devices: [] },
  });
  show(<PushSettings subject="alice" />);
  expect(await screen.findByText(p.notConfigured)).toBeTruthy();
  expect(screen.queryByRole("button", { name: p.subscribe })).toBeNull();
});

it("lists owned devices and removes a remote device", async () => {
  const user = userEvent.setup();
  const device = {
    id: "device",
    endpoint_hash: "example-hash",
    user_agent: "Firefox/123",
    last_delivered_at: null,
  };
  api.GET.mockResolvedValue({
    response: new Response(),
    data: { ...prefs, available: true, devices: [device] },
  });
  api.DELETE.mockImplementation(async () => {
    api.GET.mockResolvedValue({
      response: new Response(),
      data: { ...prefs, available: true, devices: [] },
    });
    return { response: { ok: true } };
  });
  show(<PushSettings subject="alice" />);
  expect(await screen.findByText("Firefox")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: p.unsubscribe }));
  expect(await screen.findByText(p.noDevices)).toBeTruthy();
});

it("displays the state of a subscribed browser and respects denied permission", async () => {
  vi.stubGlobal("Notification", { permission: "granted" });
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("PushManager", {});
  vi.stubGlobal("navigator", {
    serviceWorker: {
      getRegistration: async () => ({
        pushManager: {
          getSubscription: async () => ({
            endpoint: "https://push.example/device",
          }),
        },
      }),
    },
  });
  vi.stubGlobal("crypto", {
    subtle: { digest: async () => new Uint8Array([0xab]).buffer },
  });
  api.GET.mockResolvedValue({
    response: new Response(),
    data: {
      ...prefs,
      available: true,
      devices: [
        {
          id: "local",
          endpoint_hash: "ab",
          user_agent: "Firefox/123",
          last_delivered_at: null,
        },
      ],
    },
  });
  const view = show(<PushSettings subject="alice" />);
  expect(await screen.findByText(p.subscribed)).toBeTruthy();
  view.unmount();
  vi.stubGlobal("Notification", { permission: "denied" });
  show(<PushSettings subject="alice" />);
  expect(await screen.findByText(p.denied)).toBeTruthy();
  expect(screen.queryByRole("button", { name: p.subscribe })).toBeNull();
});
