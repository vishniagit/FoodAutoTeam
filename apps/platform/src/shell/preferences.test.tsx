import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { usePrefs } from "./preferences";
import { sessionKey, type Me } from "./model";
const calls = vi.hoisted(() => ({ put: vi.fn() }));
vi.mock("../api/client", () => ({ api: { PUT: calls.put } }));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("serializes changes from independent consumers so layout and profile changes cannot overwrite each other", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  const client = new QueryClient();
  const me = {
    id: "p23",
    prefs: {
      appearance_v6: true,
      theme: "light",
      density: "comfort",
      accent: "green",
      direction: "a",
      reduced_motion: false,
      screen_layouts: {},
    },
  } as unknown as Me;
  client.setQueryData(sessionKey, me);
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  calls.put.mockImplementationOnce(async () => {
    await pending;
    return { data: {}, response: new Response(null, { status: 200 }) };
  });
  calls.put.mockResolvedValue({
    data: {},
    response: new Response(null, { status: 200 }),
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => [usePrefs(me), usePrefs(me)], { wrapper });
  act(() =>
    hook.result.current[0].update({
      screen_layouts: {
        home: {
          blocks: [
            { id: "summary", width: "half", hidden: false, collapsed: false },
          ],
        },
      },
    }),
  );
  await waitFor(() => expect(calls.put).toHaveBeenCalledTimes(1));
  act(() => hook.result.current[1].update({ reduced_motion: true }));
  expect(calls.put).toHaveBeenCalledTimes(1);
  expect(hook.result.current.every((prefs) => prefs.saving)).toBe(true);
  await act(async () => release());
  await waitFor(() => expect(calls.put).toHaveBeenCalledTimes(2));
  await waitFor(() =>
    expect(hook.result.current.some((prefs) => prefs.saving)).toBe(false),
  );
  expect(calls.put.mock.calls[1][1].body).toMatchObject({
    reduced_motion: true,
    screen_layouts: {
      home: {
        blocks: [
          { id: "summary", width: "half", hidden: false, collapsed: false },
        ],
      },
    },
  });
});
it("always renders direction B for old server preferences", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  const { useAppearance } = await import("./preferences");
  renderHook(() =>
    useAppearance({
      appearance_v6: true,
      theme: "light",
      accent: "graphite",
      direction: "a",
      density: "comfort",
    } as unknown as Me["prefs"]),
  );
  expect(document.documentElement.dataset.direction).toBe("b");
});
