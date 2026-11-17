import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import Images from "./Images";
import { imagesCopy as t } from "./images-copy";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), go: vi.fn() }));
vi.mock("../../api/client", () => ({
  api: { GET: mocks.get, POST: mocks.post },
}));
vi.mock("../../experience/Navigation", () => ({
  useDrillDown: () => mocks.go,
}));
beforeEach(() => {
  mocks.get.mockReset();
  mocks.post.mockReset();
  mocks.go.mockReset();
  mocks.get.mockImplementation(async (path: string) => ({
    response: new Response(),
    data: path.endsWith("status")
      ? { can_write: true, runner_ready: true, reason: null }
      : { items: [], reason: "Нет данных: ещё нет работ" },
  }));
});
afterEach(cleanup);
function enter(write = true) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Images
        sku="sku-1"
        me={{ permissions: write ? ["content.write"] : [] } as unknown as Me}
      />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
it("reuses the attempt key after a lost response and changes it when the prompt changes", async () => {
  mocks.post.mockRejectedValue(new Error("Соединение прервано"));
  const user = enter();
  await user.type(screen.getByLabelText(t.prompt), "Товар на белом столе");
  const generate = screen.getByRole("button", { name: t.generate });
  await waitFor(() =>
    expect((generate as HTMLButtonElement).disabled).toBe(false),
  );
  await user.click(generate);
  await screen.findByText("Соединение прервано");
  const first = mocks.post.mock.calls[0][1].body;
  await user.click(generate);
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
  expect(mocks.post.mock.calls[1][1].body.idempotency_key).toBe(
    first.idempotency_key,
  );
  await user.type(screen.getByLabelText(t.prompt), " и фрукты");
  await user.click(generate);
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(3));
  expect(mocks.post.mock.calls[2][1].body.idempotency_key).not.toBe(
    first.idempotency_key,
  );
});
it("shows only history without content.write", async () => {
  enter(false);
  await screen.findByText(t.readonly);
  expect(screen.queryByLabelText(t.prompt)).toBeNull();
  expect(screen.queryByRole("button", { name: t.generate })).toBeNull();
  expect(mocks.post).not.toHaveBeenCalled();
});
it("requires a source for edits and explains a disabled runner", async () => {
  mocks.get.mockImplementation(async (path: string) => ({
    response: new Response(),
    data: path.endsWith("status")
      ? {
          can_write: true,
          runner_ready: false,
          reason: "Раннер изображений выключен",
        }
      : path.includes("workspace")
        ? { assets: [] }
        : { items: [], reason: "Нет данных" },
  }));
  const user = enter();
  await user.click(screen.getByRole("button", { name: t.edit }));
  await user.type(screen.getByLabelText(t.prompt), "Замени фон на светлый");
  await screen.findByText("Раннер изображений выключен");
  expect(
    (screen.getByRole("button", { name: t.generate }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect((screen.getByLabelText(t.upload) as HTMLInputElement).disabled).toBe(
    true,
  );
});
