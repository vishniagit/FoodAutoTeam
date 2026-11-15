import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, it, vi } from "vitest";

it("opens the platform object from a service-worker notification and fences external destinations", async () => {
  type Click = {
    notification: { data: { path: string }; close: () => void };
    waitUntil: (work: Promise<unknown>) => void;
  };
  let click: ((event: Click) => void) | undefined;
  const navigate = vi.fn().mockResolvedValue(undefined),
    focus = vi.fn();
  runInNewContext(readFileSync("public/notification-worker.js", "utf8"), {
    URL,
    self: {
      location: { origin: "https://platform.test" },
      addEventListener: (_name: string, listener: (event: Click) => void) => {
        click = listener;
      },
      clients: {
        matchAll: vi
          .fn()
          .mockResolvedValue([
            { url: "https://platform.test/home", navigate, focus },
          ]),
      },
    },
  });
  for (const [path, expected] of [
    ["/tasks/task-1", "/tasks/task-1"],
    ["//evil.test", "/home"],
    ["https://evil.test", "/home"],
  ]) {
    const waits: Promise<unknown>[] = [],
      close = vi.fn();
    click!({
      notification: { data: { path }, close },
      waitUntil: (promise) => {
        waits.push(promise);
      },
    });
    await Promise.all(waits);
    expect(close).toHaveBeenCalledOnce();
    expect(navigate).toHaveBeenLastCalledWith(
      `https://platform.test${expected}`,
    );
  }
  expect(focus).toHaveBeenCalledTimes(3);
});
