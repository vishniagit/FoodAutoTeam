import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  act,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { StatusActions, SwitchOffDialog } from "./ProductStatus";
import { changeStatus, useStatusChange } from "./status-api";
import { s } from "./status-copy";

// Like openapi-fetch: on an error it has already read the body into `error`,
// so the response itself can no longer be read or cloned.
async function failed(status: number, error: unknown) {
  const response = new Response(JSON.stringify(error), { status });
  await response.text();
  return { error, response };
}
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), POST: vi.fn() } }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
// Native select and dialog keep these tests focused on the form and mutation.
// Real Radix interactions, focus, responsive layout and axe are covered by u7.spec.
vi.mock("../../ui/overlays", async (original) => ({
  ...(await original<typeof import("../../ui/overlays")>()),
  Dialog: ({ title, children }: { title: string; children: ReactNode }) => (
    <div role="dialog" aria-label={title}>
      {children}
    </div>
  ),
}));
vi.mock("../../ui/primitives", async (original) => ({
  ...(await original<typeof import("../../ui/primitives")>()),
  Select: ({
    label,
    value,
    options,
    onChange,
  }: {
    label: string;
    value: string;
    options: { value: string; label: string }[];
    onChange: (value: string) => void;
  }) => (
    <label>
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  ),
}));
const me = { id: "head", permissions: ["catalog.read", "catalog.write"] } as Me;
function wrapper() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    Wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  };
}
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
function reasons() {
  (api.GET as unknown as import("vitest").Mock).mockResolvedValue({
    response: new Response(),
    data: {
      reasons: [
        { id: "season", label: "Сезонность" },
        { id: "discontinued", label: "Выведен из ассортимента" },
        { id: "other", label: "Другое" },
      ],
    },
  } as never);
}
it("hides every status button without catalog.write", () => {
  const { Wrapper } = wrapper();
  render(
    <Wrapper>
      <StatusActions
        target={{ id: "1", name: "Товар", status: "paused" }}
        me={{ ...me, permissions: ["catalog.read"] }}
      />
    </Wrapper>,
  );
  expect(screen.queryByRole("button")).toBeNull();
  expect(api.GET).not.toHaveBeenCalled();
});
it("blocks an unknown reason and other without a comment, and preserves server 422 text", async () => {
  reasons();
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue(
    (await failed(422, {
      detail: "Дата возврата уже прошла на сервере",
    })) as never,
  );
  const { Wrapper } = wrapper();
  render(
    <Wrapper>
      <SwitchOffDialog
        targets={[{ id: "1", name: "Товар" }]}
        me={me}
        close={vi.fn()}
        initial={{ reason: "" }}
      />
    </Wrapper>,
  );
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: s.submit(1) })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: s.submit(1) }));
  expect(screen.getByRole("alert").textContent).toBe(s.requiredReason);
  fireEvent.change(screen.getByLabelText(s.reason), {
    target: { value: "other" },
  });
  fireEvent.click(screen.getByRole("button", { name: s.submit(1) }));
  expect(screen.getByRole("alert").textContent).toBe(s.requiredNote);
  expect(api.POST).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText(s.note), {
    target: { value: "Причина" },
  });
  fireEvent.click(screen.getByRole("button", { name: s.submit(1) }));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toBe(
      "Дата возврата уже прошла на сервере",
    ),
  );
});
it("quick dates never submit the form and archiving drops the resume date", async () => {
  reasons();
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue({
    response: new Response(),
    data: {
      changed: 1,
      items: [{ id: "1", status: "archived", changed: true }],
    },
  } as never);
  const { Wrapper } = wrapper();
  const close = vi.fn();
  render(
    <Wrapper>
      <SwitchOffDialog
        targets={[{ id: "1", name: "Товар" }]}
        me={me}
        close={close}
      />
    </Wrapper>,
  );
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: s.submit(1) })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: s.quick[0] }));
  expect(api.POST).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText(s.mode), {
    target: { value: "archived" },
  });
  fireEvent.click(screen.getByRole("button", { name: s.submit(1) }));
  await waitFor(() => expect(close).toHaveBeenCalledOnce());
  expect(api.POST).toHaveBeenCalledWith("/v3/products/catalog/status", {
    body: {
      ids: ["1"],
      status: "archived",
      reason: "discontinued",
      note: null,
      resume_on: null,
    },
  });
});
it("does not turn an invalid optional Russian date into an empty date on submit", async () => {
  reasons();
  const { Wrapper } = wrapper();
  render(
    <Wrapper>
      <SwitchOffDialog
        targets={[{ id: "1", name: "Товар" }]}
        me={me}
        close={vi.fn()}
      />
    </Wrapper>,
  );
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: s.submit(1) })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.change(screen.getByLabelText(s.resume), {
    target: { value: "01.01.2020" },
  });
  fireEvent.click(screen.getByRole("button", { name: s.submit(1) }));
  expect(api.POST).not.toHaveBeenCalled();
  expect(
    screen
      .getAllByRole("alert")
      .some((alert) => alert.textContent === s.invalidDate),
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: s.quick[0] }));
  expect((screen.getByLabelText(s.resume) as HTMLInputElement).value).toMatch(
    /^\d{2}\.\d{2}\.\d{4}$/,
  );
});
it("undo restores only changed products and invalidates operational screens", async () => {
  (api.POST as unknown as import("vitest").Mock)
    .mockResolvedValueOnce({
      response: new Response(),
      data: {
        changed: 1,
        items: [
          { id: "1", status: "archived", changed: true },
          { id: "2", status: "archived", changed: false },
        ],
      },
    } as never)
    .mockResolvedValueOnce({
      response: new Response(),
      data: {
        changed: 1,
        items: [{ id: "1", status: "draft", changed: true }],
      },
    } as never);
  const { Wrapper, client } = wrapper();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { result } = renderHook(() => useStatusChange(), { wrapper: Wrapper });
  await act(() =>
    result.current.mutateAsync({
      ids: ["1", "2"],
      status: "archived",
      reason: "discontinued",
    }),
  );
  const options = vi.mocked(toast.success).mock.calls[0][1];
  expect(options?.action).toMatchObject({ label: s.undo });
  await act(async () => {
    const action = options?.action;
    if (action && typeof action === "object" && "onClick" in action)
      action.onClick({} as never);
  });
  await waitFor(() =>
    expect(api.POST).toHaveBeenLastCalledWith("/v3/products/catalog/status", {
      body: { ids: ["1"], status: "active" },
    }),
  );
  await waitFor(() =>
    expect(toast.success).toHaveBeenLastCalledWith(s.restored(1), {
      description: s.draftReturned,
    }),
  );
  expect(invalidate).toHaveBeenCalledWith({
    queryKey: ["platform", "insights"],
  });
  expect(invalidate).toHaveBeenCalledWith({
    queryKey: ["platform", "products"],
  });
});
it("keeps validation array messages from the server", async () => {
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue(
    (await failed(422, { detail: [{ msg: "Too long" }] })) as never,
  );
  await expect(
    changeStatus({ ids: ["1"], status: "paused", reason: "other" }),
  ).rejects.toThrow("Too long");
});
it("shows the server refusal, not a body-already-read error (XF3)", async () => {
  (api.POST as unknown as import("vitest").Mock).mockResolvedValue(
    (await failed(403, { detail: "Недостаточно прав" })) as never,
  );
  await expect(
    changeStatus({ ids: ["1"], status: "paused", reason: "season" }),
  ).rejects.toThrow("Недостаточно прав");
});
