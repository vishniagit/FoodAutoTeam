import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Me } from "../../shell/model";
import BlockAI from "./BlockAI";
import DaySummary from "./DaySummary";
import PriceAdvice from "./PriceAdvice";
import Anomalies from "./Anomalies";
import AIAdmin from "../settings/AIAdmin";
import { ai } from "./copy";

const mocks = vi.hoisted(() => ({
  GET: vi.fn<
    (path: string, options?: { body?: unknown }) => Promise<unknown>
  >(),
  POST: vi.fn<
    (path: string, options?: { body?: unknown }) => Promise<unknown>
  >(),
  PUT: vi.fn<
    (path: string, options?: { body?: unknown }) => Promise<unknown>
  >(),
}));
vi.mock("../../api/client", () => ({ api: mocks }));
const me = {
  id: "person",
  roles: ["head"],
  sections: ["settings"],
  permissions: ["reports.read", "finance.read", "catalog.write", "tasks.write"],
} as Me;
const ok = (data: unknown) => ({
  data,
  response: new Response(null, { status: 200 }),
});
const done = (result: unknown) => ({
  id: "job",
  status: "done",
  result,
  error: null,
  decision: null,
});
function mount(element: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{element}</QueryClientProvider>,
  );
}
beforeEach(() => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  mocks.GET.mockResolvedValue(ok({ job: null }) as never);
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("saves a new private context for an explicit follow-up and never publishes", async () => {
  mocks.POST.mockImplementation(
    async (path) =>
      ok(
        path === "/v3/ai/block-context"
          ? { id: "ctx" }
          : done({
              summary: "Отклонение по видимым данным",
              drivers: [],
              next_steps: ["Проверить остатки"],
              caveats: [],
            }),
      ) as never,
  );
  mount(
    <StrictMode>
      <BlockAI
        context={{
          block_id: "sales",
          title: "Продажи",
          period: "Сегодня",
          filters: { provider: "wb" },
          values: "10 шт.",
        }}
        me={me}
        href="/sales"
        close={vi.fn()}
      />
    </StrictMode>,
  );
  await screen.findByText("Отклонение по видимым данным");
  await userEvent.type(screen.getByLabelText(ai.question), "Что проверить?");
  await userEvent.click(screen.getByRole("button", { name: ai.clarify }));
  await waitFor(() => expect(mocks.POST).toHaveBeenCalledTimes(4));
  const requests = mocks.POST.mock.calls.filter(
    ([path]) => path === "/v3/ai/block-context",
  );
  expect(requests[1][1]?.body).toMatchObject({
    question: "Что проверить?",
    values: "10 шт.",
  });
  expect(
    mocks.POST.mock.calls.every(([path]) => path.startsWith("/v3/ai/")),
  ).toBe(true);
});

it("shows the disabled route and the budget error", async () => {
  mocks.POST.mockResolvedValue({
    error: { detail: "Месячный бюджет ИИ исчерпан" },
    response: new Response(null, { status: 409 }),
  } as never);
  mount(<PriceAdvice sku="sku" me={me} />);
  await userEvent.click(screen.getByRole("button", { name: ai.calculatePrice }));
  const alert = await screen.findByRole("alert");
  // U22: the shared AI progress shows the error with a retry next to it.
  expect(alert.textContent).toContain("Месячный бюджет ИИ исчерпан");
  expect(screen.getByRole("button", { name: "Повторить" })).toBeTruthy();
});

it("shows a price draft and creates a human task only after Apply", async () => {
  mocks.POST.mockImplementation(
    async (path) =>
      ok(
        path.endsWith("apply-price")
          ? { task_id: "task" }
          : done({
              action: "raise",
              provider: "wb",
              price: "110",
              why: "Подтверждённая маржа",
              expected_effect: "Эффект неизвестен",
              risks: [],
            }),
      ) as never,
  );
  mount(<PriceAdvice sku="sku" me={me} />);
  await userEvent.click(screen.getByRole("button", { name: ai.calculatePrice }));
  await screen.findByText("Подтверждённая маржа");
  expect(mocks.POST).toHaveBeenCalledTimes(1);
  await userEvent.click(screen.getByRole("button", { name: ai.apply }));
  await screen.findByText(ai.applied);
  expect(mocks.POST.mock.calls[1]).toEqual([
    "/v3/ai/jobs/{job_id}/apply-price",
    { params: { path: { job_id: "job" } }, body: { confirmed: true } },
  ]);
});

it("refreshes the day summary and shows its three facts", async () => {
  mocks.POST.mockResolvedValue(
    ok(
      done({
        headline: "Сводка по доступным данным",
        points: ["Продажи стабильны", "Проверить отзывы", "Проверить задачи"],
        first_step: "Начать с отзывов",
      }),
    ) as never,
  );
  mount(<DaySummary me={me} />);
  await screen.findByText(ai.empty);
  await userEvent.click(screen.getByRole("button", { name: ai.refresh }));
  await screen.findByText("Начать с отзывов");
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
});

it.each([
  { enabled: false, reason: "нет данных: ИИ-функция выключена в настройках ИИ" },
  { enabled: true, reason: "нет данных: месячный бюджет ИИ исчерпан" },
])("explains day-summary unavailability before requesting a model", async ({ enabled, reason }) => {
  mocks.GET.mockImplementation(async (path) =>
    ok(path.endsWith("/availability") ? { enabled, available: false, reason } : { job: null }),
  );
  mount(<DaySummary me={me} />);
  await screen.findByText(enabled ? reason : ai.summaryDisabled);
  const refresh = screen.queryByRole<HTMLButtonElement>("button", { name: ai.refresh });
  expect(refresh?.disabled ?? !enabled).toBe(true);
  if (!enabled) expect(refresh).toBeNull();
  expect(mocks.POST).not.toHaveBeenCalled();
});

it("opens anomalies and asks for an explanation without changing business data", async () => {
  mocks.GET.mockResolvedValue(
    ok({
      items: [
        {
          kind: "sales",
          object: "Гранола",
          metric: "units",
          value: "20",
          expected: "10",
          z: 10,
          day: "2026-11-16",
          href: "/sales",
        },
      ],
    }) as never,
  );
  mocks.POST.mockResolvedValue(
    ok(
      done({
        summary: "Причина неизвестна",
        drivers: [],
        next_steps: [],
        caveats: [],
      }),
    ) as never,
  );
  const go = vi.fn();
  mount(<Anomalies me={me} go={go} />);
  await userEvent.click(await screen.findByRole("button", { name: ai.open }));
  expect(go).toHaveBeenCalledWith("/sales");
  await userEvent.click(screen.getByRole("button", { name: ai.why }));
  await screen.findByText("Причина неизвестна");
  expect(mocks.POST).toHaveBeenCalledTimes(1);
});

it("F21: keeps the product name apart from the platform and metric of an anomaly", async () => {
  mocks.GET.mockResolvedValue(
    ok({
      items: [
        {
          kind: "sales",
          object: "Хлебцы новое ассорти суперфудов · ozon",
          metric: "units",
          value: "0",
          expected: "1",
          z: 4,
          day: "2026-10-28",
          href: "/sales",
        },
      ],
    }) as never,
  );
  mount(<Anomalies me={me} go={vi.fn()} />);
  const name = await screen.findByText("Хлебцы новое ассорти суперфудов");
  expect(name.className).toContain("ai-anomaly-name");
  // U22: the second line says what happened against the usual level.
  // V25: a drop is marked with the shared attention look (icon + text) inside that line.
  const what = screen.getByText("Продажи Ozon упали до 0 шт. за день (обычно 1 шт.)");
  expect(what.closest(".ai-anomaly-what")).not.toBeNull();
  expect(what.closest(".attention-mark")?.getAttribute("data-attention")).toBeTruthy();
});

it("shows names for budget users and task limit and spend together", async () => {
  mocks.GET.mockImplementation(
    async (path) =>
      ok(
        path.endsWith("/admin")
          ? {
              budgets: [
                {
                  scope: "user",
                  scope_key: "a".repeat(64),
                  scope_label: "Руководитель",
                  monthly_limit: "100",
                  spent: "10",
                },
                {
                  scope: "task",
                  scope_key: "day_summary",
                  scope_label: ai.summary,
                  monthly_limit: "50",
                  spent: "5",
                },
              ],
            }
          : path.endsWith("/tasks")
            ? {
                tasks: [
                  {
                    code: "day_summary",
                    label: ai.summary,
                    version: 1,
                    enabled: true,
                  },
                ],
              }
            : [],
      ) as never,
  );
  mount(<AIAdmin />);
  await screen.findByText("Руководитель");
  expect(screen.queryByText("a".repeat(64))).toBeNull();
  expect(screen.getByText(ai.limit)).toBeTruthy();
});
