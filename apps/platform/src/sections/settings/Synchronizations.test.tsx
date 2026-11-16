import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import Synchronizations from "./Synchronizations";
import { unitSync as t } from "../finance/unit-sync-copy";
const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
vi.mock("./Streams", () => ({ default: () => null }));
const ok = (data: unknown) =>
  Promise.resolve({ data, response: new Response(null, { status: 200 }) });
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
function mount(write = true) {
  api.GET.mockImplementation((path: string) =>
    ok(
      path === "/v3/settings/synchronizations"
        ? {
            items: [
              {
                id: "unit",
                name: "ЮНИТ ОБЩИЙ",
                version: 2,
                status: "ready",
                can_review: true,
                profile: "unit_economics_v1",
                latest_run_id: "run",
              },
            ],
          }
        : path.endsWith("/runs")
          ? {
              items: [],
              jobs: [
                {
                  id: "failed",
                  state: "failed",
                  error_code: "source_access_required",
                  created_at: "2026-11-16T00:40:00Z",
                  run_id: null,
                },
              ],
            }
          : path === "/v3/settings/onec-stock"
            ? { sources: [] }
            : {
                source_version: 2,
                preview_hash: "a".repeat(64),
                can_apply: true,
                rows: [
                  {
                    id: "cost",
                    article: "Альфа",
                    kind: "cost",
                    month: "2026-10",
                    action: "changed",
                    can_apply: true,
                    selected_default: true,
                    values: { unit_cost: "123" },
                  },
                  {
                    id: "bad",
                    article: "Бета",
                    kind: "cost",
                    reason: "invalid_values",
                    can_apply: false,
                    action: "new",
                  },
                ],
              },
    ),
  );
  api.POST.mockImplementation(() => ok({ state: "queued" }));
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Synchronizations
        me={
          {
            permissions: ["finance.read", ...(write ? ["finance.write"] : [])],
          } as Me
        }
      />
    </QueryClientProvider>,
  );
}
it("запрос синхронизации ставит конкретный источник в очередь с CAS-версией", async () => {
  mount();
  await userEvent.click(await screen.findByRole("button", { name: t.now }));
  expect(api.POST).toHaveBeenCalledWith(
    "/v3/finance/linked-sources/{identity}/sync",
    {
      params: { path: { identity: "unit" } },
      body: { version: 2, request_key: expect.any(String) },
    },
  );
});
it("предпросмотр отправляет только выбранные допустимые изменения", async () => {
  mount();
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: t.preview }));
  const dialog = screen.getByRole("dialog");
  await within(dialog).findByRole("checkbox", { name: `${t.select}: Альфа` });
  expect(
    within(dialog)
      .getByRole("checkbox", { name: `${t.select}: Альфа` })
      .getAttribute("data-state"),
  ).toBe("checked");
  expect(
    within(dialog)
      .getByRole("checkbox", { name: `${t.select}: Бета` })
      .closest("fieldset")?.disabled,
  ).toBe(true);
  await user.click(within(dialog).getByRole("button", { name: t.accept }));
  expect(api.POST).toHaveBeenCalledWith(
    "/v3/finance/source-runs/{identity}/apply",
    {
      params: { path: { identity: "run" } },
      body: {
        source_version: 2,
        preview_hash: "a".repeat(64),
        selected_rows: ["cost"],
        activate: false,
        request_key: expect.any(String),
      },
    },
  );
});
it("право чтения скрывает запуск и применение", async () => {
  mount(false);
  await screen.findByText("ЮНИТ ОБЩИЙ");
  expect(screen.queryByRole("button", { name: t.now })).toBeNull();
});
it("история сохраняет неуспешный запуск без несуществующего предпросмотра", async () => {
  mount();
  await userEvent.click(await screen.findByRole("button", { name: t.history }));
  const dialog = screen.getByRole("dialog");
  expect(
    await within(dialog).findByText(t.errors.source_access_required),
  ).toBeTruthy();
  expect(within(dialog).getByText("16.11.2026, 03:40")).toBeTruthy();
  expect(within(dialog).queryByRole("button", { name: t.preview })).toBeNull();
});
