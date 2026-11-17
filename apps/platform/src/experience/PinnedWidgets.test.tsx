import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Me } from "../shell/model";
import { PinnedWidget } from "./PinnedWidgets";
const state = vi.hoisted(() => ({
  loads: vi.fn(),
  intersect: undefined as
    undefined | ((entries: { isIntersecting: boolean }[]) => void),
}));
vi.mock("./context", () => ({
  useExperience: () => ({ me: { prefs: {} }, update: vi.fn(), go: vi.fn() }),
}));
vi.mock("./PinnedSource", () => ({
  default: () => {
    state.loads();
    return <p>Данные виджета</p>;
  },
}));
vi.mock("../ui/primitives", () => ({
  Card: ({ children }: { children: React.ReactNode }) => (
    <section>{children}</section>
  ),
  Button: ({
    children,
    onClick,
  }: {
    children: React.ReactNode;
    onClick: () => void;
  }) => <button onClick={onClick}>{children}</button>,
  EmptyState: ({ title }: { title: string }) => <p>{title}</p>,
  Skeleton: () => <p>Загрузка</p>,
}));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  state.loads.mockClear();
});
const pin = {
  block_id: "finance.summary",
  route: "/finance",
  tab: "pnl",
  added_at: "2026-11-17T00:00:00Z",
};
it("does not import or mount source data when current access was revoked", () => {
  render(<PinnedWidget me={{ permissions: ["sales.read"] } as Me} pin={pin} />);
  expect(screen.getByText("Нет доступа")).toBeTruthy();
  expect(state.loads).not.toHaveBeenCalled();
});
it("mounts the source only after its card becomes visible", async () => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: typeof state.intersect) {
        state.intersect = callback;
      }
      observe() {}
      disconnect() {}
    },
  );
  render(
    <PinnedWidget me={{ permissions: ["finance.read"] } as Me} pin={pin} />,
  );
  expect(state.loads).not.toHaveBeenCalled();
  await act(async () => state.intersect?.([{ isIntersecting: true }]));
  expect(await screen.findByText("Данные виджета")).toBeTruthy();
  expect(state.loads).toHaveBeenCalledTimes(1);
});
