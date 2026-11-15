import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { t } from "./p18-copy";
import { p27 } from "../../i18n/p27";
import { adminKey } from "./p18-model";
import TelegramReport from "./TelegramReport";
const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn(), PUT: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
const initial = {
  version: 1,
  settings: {
    title: "Отчёт",
    enabled: false,
    targets: [],
    providers: ["wb"],
    sections: ["total"],
    period: "last_7_days",
    comparison_mode: "auto",
    frequency: "weekly",
    weekday: 0,
    monthday: 1,
    run_time: "07:00",
    timezone: "UTC",
    top_count: 5,
    comparison: true,
    show_codes: false,
    send_incomplete: false,
  },
  connection: { destinations: [] },
};
function setup(linked = true) {
  api.GET.mockImplementation((path: string) =>
    ok(
      path.endsWith("/bot")
        ? { linked, link_ready: true, expires_at: "2026-12-01T00:00:00Z" }
        : path.endsWith("/history") || path.endsWith("/presets")
          ? { items: [] }
          : initial,
    ),
  );
  const query = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={query}>
      <TelegramReport />
    </QueryClientProvider>,
  );
  return { query, user: userEvent.setup() };
}
beforeEach(() =>
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  ),
);
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
describe("Telegram: делегированные настройки", () => {
  it("сохраняет локальный черновик при обновлении из меню бота", async () => {
    const { user, query } = setup();
    const title = await screen.findByRole("textbox", { name: t.name });
    await user.clear(title);
    await user.type(title, "Локальный черновик");
    act(() =>
      query.setQueryData([...adminKey, "telegram"], {
        ...initial,
        version: 2,
        settings: { ...initial.settings, title: "Версия из Telegram" },
      }),
    );
    await screen.findByText(p27.changedElsewhere);
    expect((title as HTMLInputElement).value).toBe("Локальный черновик");
    expect(screen.getByText(p27.botMenu)).toBeTruthy();
  });
  it("убирает истёкший код и позволяет отменить ещё не привязанные коды", async () => {
    const { user } = setup(false);
    api.POST.mockImplementation((path: string) =>
      ok(
        path.endsWith("/link")
          ? {
              command: "/link synthetic",
              expires_at: new Date(Date.now() - 1).toISOString(),
            }
          : { linked: false },
      ),
    );
    await user.click(await screen.findByRole("button", { name: t.link }));
    await screen.findByText(p27.commandExpired);
    expect(screen.queryByText("/link synthetic")).toBeNull();
    await user.click(screen.getByRole("button", { name: p27.commandCancel }));
    expect(api.POST).toHaveBeenLastCalledWith(
      "/v3/settings/telegram/bot/revoke",
    );
  });
});
