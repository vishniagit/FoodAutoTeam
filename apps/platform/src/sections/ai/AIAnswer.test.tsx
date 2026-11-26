import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AIAnswer } from "./AIAnswer";
import { ai } from "./copy";

const api = vi.hoisted(() => ({ GET: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));
afterEach(cleanup);

const answer = { summary: "Все карточки привязаны.", drivers: [], next_steps: ["Проверить новые карточки"], caveats: [] };

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AIAnswer id="job-1" close={() => undefined} />
    </QueryClientProvider>,
  );
}

it("показывает готовый ответ ИИ, открытый из панели заданий", async () => {
  api.GET.mockResolvedValue({ data: { id: "job-1", status: "done", result: answer }, response: new Response(null, { status: 200 }) });
  mount();
  expect(await screen.findByText(answer.summary)).toBeTruthy();
  expect(screen.getByText(ai.answer)).toBeTruthy();
  expect(api.GET).toHaveBeenCalledWith("/v3/ai/jobs/{job_id}", expect.objectContaining({ params: { path: { job_id: "job-1" } } }));
});

it("пока ответ готовится, говорит об этом", async () => {
  api.GET.mockResolvedValue({ data: { id: "job-1", status: "running", result: null }, response: new Response(null, { status: 200 }) });
  mount();
  expect(await screen.findByText(ai.answerPending)).toBeTruthy();
});
