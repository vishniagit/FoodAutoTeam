import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import AIReview, { reviewKey } from "./AIReview";
import TablesIntro from "./TablesIntro";
import TemplateGallery, { FRESH_KEY } from "./TemplateGallery";
import { syncedLabel } from "./SourceBar";
import { t24 } from "../../i18n/t24";
import type { Column, Row, Run } from "./model";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { GET: mocks.get, POST: mocks.post } }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const column = (key: string, type: Column["type"], config = {}): Column => ({
  id: "c-" + key,
  key,
  title: key === "topics" ? "Темы" : "Отзыв",
  type,
  config,
  position: 0,
  width: 160,
  hidden: false,
  version: 1,
});
const run = (id: string, value: unknown, confidence = "high"): Run => ({
  id,
  row_id: "r" + id,
  column_id: "c-topics",
  status: "done",
  output: { value, confidence, reason: "Упомянута коробка" },
  error: null,
  job_id: null,
  prompt_hash: "h",
  created_at: "2026-11-18T10:00:00Z",
  finished_at: null,
  row_name: "Отзыв " + id,
});
const row = (id: string, topics: unknown = null): Row => ({
  id,
  cells: { text: "Коробка мятая", topics },
  version: 1,
  position: 1,
  missing: {},
  stale: [],
});
const columns = [column("text", "text"), column("topics", "ai", { kind: "tags", choices: ["Упаковка", "Вкус"] })];

describe("T24 review panel", () => {
  it("maps A/R/J/K (and the Russian layout) to decisions", () => {
    expect(reviewKey("a")).toBe("accept");
    expect(reviewKey("Ф")).toBe("accept");
    expect(reviewKey("r")).toBe("reject");
    expect(reviewKey("j")).toBe("next");
    expect(reviewKey("K")).toBe("previous");
    expect(reviewKey("x")).toBeNull();
  });

  it("shows was → proposed with confidence and reason; keys decide the current proposal", () => {
    const decide = vi.fn();
    render(
      <AIReview
        columns={columns}
        runs={[run("1", ["Упаковка"]), run("2", ["Вкус"], "medium")]}
        rows={[row("r1", ["Вкус"]), row("r2")]}
        writable
        busy={false}
        decide={decide}
      />,
    );
    expect(screen.getAllByTestId("ai-proposal")).toHaveLength(2);
    expect(screen.getAllByText("Упомянута коробка")).toHaveLength(2);
    expect(screen.getByText("средняя")).toBeTruthy();
    const list = screen.getByTestId("ai-review-list");
    fireEvent.keyDown(list, { key: "a" });
    expect(decide).toHaveBeenLastCalledWith({ run_ids: ["1"] }, "accepted");
    fireEvent.keyDown(list, { key: "j" });
    fireEvent.keyDown(list, { key: "r" });
    expect(decide).toHaveBeenLastCalledWith({ run_ids: ["2"] }, "rejected");
    expect(screen.getAllByTestId("ai-proposal")[1].getAttribute("aria-current")).toBe("true");
    fireEvent.keyDown(list, { key: "k" });
    expect(screen.getAllByTestId("ai-proposal")[0].getAttribute("aria-current")).toBe("true");
    fireEvent.click(screen.getByText(/Принять все высокой уверенности \(1\)/));
    expect(decide).toHaveBeenLastCalledWith({ filter: { column: undefined, confidence: "high" } }, "accepted");
  });

  it("on a phone shows one card: swipe right accepts, left rejects, buttons duplicate them", () => {
    const decide = vi.fn();
    render(
      <AIReview
        columns={columns}
        runs={[run("1", ["Упаковка"]), run("2", ["Вкус"])]}
        rows={[row("r1"), row("r2")]}
        writable
        busy={false}
        decide={decide}
        narrow
      />,
    );
    const card = screen.getByTestId("ai-proposal");
    expect(screen.getByText(t24.review.counter(1, 2), { exact: false })).toBeTruthy();
    fireEvent.pointerDown(card, { clientX: 10 });
    fireEvent.pointerUp(card, { clientX: 200 });
    expect(decide).toHaveBeenLastCalledWith({ run_ids: ["1"] }, "accepted");
    fireEvent.pointerDown(card, { clientX: 200 });
    fireEvent.pointerUp(card, { clientX: 10 });
    expect(decide).toHaveBeenLastCalledWith({ run_ids: ["1"] }, "rejected");
    fireEvent.click(screen.getByRole("button", { name: t24.review.skip }));
    expect(screen.getByText(t24.review.counter(2, 2), { exact: false })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Принять$/ }));
    expect(decide).toHaveBeenLastCalledWith({ run_ids: ["2"] }, "accepted");
  });

  it("explains what to do when there are no proposals yet", () => {
    render(<AIReview columns={columns} runs={[]} rows={[]} writable busy={false} decide={vi.fn()} />);
    expect(screen.getByText(t24.review.empty)).toBeTruthy();
  });
});

describe("T24 onboarding and gallery", () => {
  it("keeps the explainer to two lines with «Подробнее», and teaches by example when there are no tables", () => {
    const go = vi.fn();
    const { unmount } = render(<TablesIntro go={go} />);
    expect(screen.getByText(t24.intro.line1)).toBeTruthy();
    fireEvent.click(screen.getByText(t24.intro.more));
    expect(go).toHaveBeenCalledWith("/help?section=tables");
    unmount();
    render(<TablesIntro go={go} empty />);
    expect(screen.getByText(t24.empty.title)).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("creates a template table in one request and opens it with the sample highlighted", async () => {
    mocks.get.mockResolvedValue({
      data: {
        items: [
          {
            id: "reviews",
            title: "Отзывы: темы и тональность",
            outcome: "Отзывы за 90 дней",
            source: "reviews",
            source_title: "Отзывы",
            refresh: "daily",
            needs_file: false,
            columns: [{ title: "Темы", kind: "tags", rule: "О чём отзыв" }],
            preview: [
              { input: "Пришёл мятый", result: "Негатив · Упаковка" },
              { input: "Вкусно", result: "Позитив · Вкус" },
              { input: "Сухой", result: "Негатив · Текстура" },
            ],
          },
        ],
      },
      response: new Response(),
    });
    const table = { id: "t1", name: "Отзывы: темы и тональность" };
    mocks.post.mockResolvedValue({ data: table, response: new Response() });
    const open = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <TemplateGallery open={open} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Отзывы: темы и тональность")).toBeTruthy();
    expect(screen.getByText("Негатив · Упаковка")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Создать: Отзывы/ }));
    await waitFor(() => expect(open).toHaveBeenCalledWith(table));
    expect(mocks.post).toHaveBeenCalledWith("/v3/tables/from-template", {
      body: expect.objectContaining({ template: "reviews", request_key: expect.any(String) }),
    });
    expect(sessionStorage.getItem(FRESH_KEY)).toBe("t1");
  });

  it("labels the refresh time of a source", () => {
    const now = new Date("2026-11-18T10:00:00");
    expect(syncedLabel(null, now)).toBe(t24.source.never);
    expect(syncedLabel("2026-11-18T07:10:00", now)).toContain("сегодня 07:10");
  });
});
