import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, it, vi } from "vitest";
import { notificationPath } from "./notification-model";

type WorkerEvent = {
  notification?: { data: { path: string }; close: () => void };
  waitUntil: (work: Promise<unknown>) => void;
};

function worker(response: { status: number; items?: unknown[] } = { status: 200 }) {
  const handlers = new Map<string, (event: WorkerEvent) => void>();
  const showNotification = vi.fn().mockResolvedValue(undefined);
  const fetch = vi.fn().mockResolvedValue({
    status: response.status,
    ok: response.status === 200,
    json: async () => ({ items: response.items ?? [] }),
  });
  const navigate = vi.fn().mockResolvedValue(undefined);
  const focus = vi.fn();
  runInNewContext(readFileSync("public/notification-worker.js", "utf8"), {
    URL,
    URLSearchParams,
    fetch,
    caches: { open: async () => ({ match: async () => ({ text: async () => "device-a" }) }) },
    self: {
      location: { origin: "https://platform.test" },
      addEventListener: (name: string, listener: (event: WorkerEvent) => void) => handlers.set(name, listener),
      registration: { showNotification },
      clients: {
        matchAll: async () => [{ url: "https://platform.test/home", navigate, focus }],
      },
    },
  });
  async function dispatch(name: string, notification?: WorkerEvent["notification"]) {
    const work: Promise<unknown>[] = [];
    handlers.get(name)!({ notification, waitUntil: (promise) => work.push(promise) });
    await Promise.all(work);
  }
  return { dispatch, navigate, focus, fetch, showNotification };
}

it.each([
  ["/tasks/approvals?id=a", "/home"],
  ["/sales/reviews", "/feedback"],
  ["/products/discovery?research=one", "/new-products"],
  ["/factory?tab=queue&action=a-1", "/factory?tab=queue&action=a-1"],
  ["/tasks/task-1", "/tasks/task-1"],
  ["//evil.test", "/home"],
  ["https://evil.test", "/home"],
])("routes a push click for %s through the inbox mapping", async (path, expected) => {
  const { dispatch, navigate, focus } = worker();
  const close = vi.fn();
  await dispatch("notificationclick", { data: { path }, close });
  const url = new URL(navigate.mock.calls[0][0]);
  expect(url.origin).toBe("https://platform.test");
  expect(url.pathname).toBe("/notification/open");
  expect(url.searchParams.get("ref")).toBe(path);
  expect(notificationPath(url.searchParams.get("ref")) ?? "/home").toBe(expected);
  expect(close).toHaveBeenCalledOnce();
  expect(focus).toHaveBeenCalledOnce();
});

it("loads unread text with the platform cookie and its subscription ID after an empty push", async () => {
  const { dispatch, fetch, showNotification } = worker({ status: 200, items: [
    { id: "one", unread: true, href: "/tasks/t", title: "Новая задача", description: "Проверка" },
    { id: "old", unread: false, title: "Старое уведомление" },
  ] });
  await dispatch("push");
  expect(fetch).toHaveBeenCalledWith(
    "/api/notifications/inbox?state=unread&limit=3&push=true&device_id=device-a",
    { credentials: "same-origin", cache: "no-store", redirect: "error" },
  );
  expect(showNotification).toHaveBeenCalledExactlyOnceWith("Новая задача", {
    body: "Проверка", tag: "one", icon: "/icon-192.png", data: { path: "/tasks/t" },
  });
});

it.each([
  [200, "Новые уведомления в SlimTeam"],
  [401, "Войдите в SlimTeam, чтобы видеть уведомления"],
])("shows one fallback notification on HTTP %d without unread items", async (status, title) => {
  const { dispatch, showNotification } = worker({ status });
  await dispatch("push");
  expect(showNotification).toHaveBeenCalledExactlyOnceWith(title, {
    tag: "slimteam-push", icon: "/icon-192.png",
  });
});
