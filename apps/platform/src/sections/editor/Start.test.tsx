import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import type { Me } from "../../shell/model";
import Start from "./Start";
import { start as t } from "./start-copy";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { GET: mocks.get } }));
vi.mock("../../experience/Navigation", () => ({
  useScreenParams: () => new URLSearchParams("product_q=нет"),
}));
vi.mock("../../experience/context", () => ({ useExperience: () => null }));
afterEach(cleanup);
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver;

it("E26: empty start sections are one line with an action", async () => {
  mocks.get.mockImplementation(async (path: string) => ({
    response: new Response(),
    data: path.endsWith("projects")
      ? { items: [], next_cursor: null, reason: null }
      : { items: [], next_cursor: null, reason: null, categories: [] },
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Start me={{ permissions: ["design.write"] } as unknown as Me} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(t.noProjects + ".")).toBeTruthy();
  expect(screen.getByRole("button", { name: t.products })).toBeTruthy();
  expect(await screen.findByText(t.noProducts + ".")).toBeTruthy();
  expect(screen.getByRole("button", { name: t.reset })).toBeTruthy();
  expect(screen.getByRole("heading", { name: t.templates })).toBeTruthy();
});
