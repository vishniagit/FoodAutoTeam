import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import { p27 as t } from "../../i18n/p27";
import OnecStock from "./OnecStock";
import { copyPrivateText, freshnessLabel } from "./onec-model";

const api = vi.hoisted(() => ({
  GET: vi.fn(),
  POST: vi.fn(),
  PUT: vi.fn(),
  DELETE: vi.fn(),
}));
vi.mock("../../api/client", () => ({ api }));
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
const secret = "onec_synthetic_once_only";
const data = {
  key: null,
  matched: null,
  unmatched: null,
  rows: null,
  history: [],
  freshness: {
    status: "unconfigured",
    settings: {
      version: 0,
      warning_hours: 24,
      task_hours: 48,
      notification_role: "buyer",
    },
  },
  warehouse_freshness: { status: "no_data", stock_fresh: null },
};
beforeEach(() => {
  api.GET.mockImplementation(() => ok(data));
  api.POST.mockImplementation(() => ok({ key: secret }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

function setup(write = true) {
  const query = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const me = {
    roles: ["head"],
    permissions: [
      "integrations.read",
      ...(write ? ["integrations.write"] : []),
    ],
  } as Me;
  const view = render(
    <QueryClientProvider client={query}>
      <OnecStock me={me} />
    </QueryClientProvider>,
  );
  return { query, view, user: userEvent.setup() };
}
describe("1С: ключ и права", () => {
  it("показывает ключ один раз, очищает при закрытии и не кладёт в кэш", async () => {
    const { query, user } = setup();
    await user.click(await screen.findByRole("button", { name: t.issue }));
    await screen.findByText(secret);
    expect(
      JSON.stringify(
        query
          .getQueryCache()
          .getAll()
          .map((q) => q.state.data),
      ),
    ).not.toContain(secret);
    expect(
      JSON.stringify(
        query
          .getMutationCache()
          .getAll()
          .map((m) => m.state.data),
      ),
    ).not.toContain(secret);
    await user.click(screen.getByRole("button", { name: t.close }));
    expect(screen.queryByText(secret)).toBeNull();
    await user.click(screen.getByRole("button", { name: t.refresh }));
    await waitFor(() => expect(api.GET).toHaveBeenCalledTimes(3));
    expect(screen.queryByText(secret)).toBeNull();
  });
  it("показывает просмотр без операций записи", async () => {
    setup(false);
    await screen.findByText(t.noKey);
    expect(screen.queryByRole("button", { name: t.issue })).toBeNull();
    expect(screen.queryByRole("button", { name: t.save })).toBeNull();
    expect(screen.getAllByText(/нет данных/i).length).toBeGreaterThan(0);
  });
  it("требует подтверждение ротации, отмена не выпускает ключ", async () => {
    api.GET.mockImplementation(() =>
      ok({ ...data, key: { prefix: "onec_old", created_at: "2026-11-15" } }),
    );
    const { user } = setup();
    await user.click(await screen.findByRole("button", { name: t.rotate }));
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: t.cancel }));
    expect(api.POST).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: t.rotate }));
    await user.click(screen.getByRole("button", { name: t.confirm }));
    await screen.findByText(secret);
    expect(api.POST).toHaveBeenCalledOnce();
  });
  it("сохраняет подсказку ручного копирования при недоступном clipboard", async () => {
    vi.spyOn(navigator, "clipboard", "get").mockReturnValue(
      undefined as unknown as Clipboard,
    );
    expect(await copyPrivateText(secret)).toBe(t.copyFailed);
  });
  it("проверяет ключ через dry-run и очищает поле после отправки", async () => {
    api.GET.mockImplementation(() => ok({ ...data, key_active: true }));
    api.POST.mockImplementation(() =>
      ok({ ok: true, code: "key_valid", detail: "Ключ действует" }),
    );
    const { user, query } = setup();
    await user.click(await screen.findByRole("button", { name: t.checkKey }));
    const input = screen.getByLabelText(t.checkKeyInput);
    await user.type(input, secret);
    await user.click(
      screen.getByRole("dialog").querySelector("button[type=submit]")!,
    );
    await screen.findByText("Ключ действует");
    expect(input).toHaveProperty("value", "");
    expect(api.POST).toHaveBeenCalledWith("/v3/settings/onec-stock/check-key", {
      params: { header: { "X-Integration-Key": secret } },
    });
    expect(query.getMutationCache().getAll()).toHaveLength(0);
  });
  it("показывает длительность просрочки в часах и днях", () => {
    expect(freshnessLabel({ status: "current" })).toBe("Свежие");
    expect(freshnessLabel({ status: "warning", age_seconds: 7200 })).toBe(
      "Устарели 2 часа",
    );
    expect(freshnessLabel({ status: "overdue", age_seconds: 259200 })).toBe(
      "Устарели 3 дня",
    );
  });
});
