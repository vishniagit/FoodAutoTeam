import { beforeEach, expect, it } from "vitest";
import {
  answerDraft,
  commandQuestion,
  history,
  readAnswer,
  remember,
  transferAnswer,
  type Answer,
} from "./model";
import { defaultQuery } from "../reports/model";
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState({}, "", "/");
});
const answer = {
  job: {
    id: "job",
    status: "done",
    task_code: "nl_report_query",
    subject_id: "question",
    result: null,
    error: null,
    decision: null,
    rating: null,
    created_at: "2026-11-16T00:00:00Z",
    finished_at: null,
  },
  query: {
    ...defaultQuery,
    metrics: ["units"],
    dimensions: ["provider"],
    filters: { provider: ["ozon"] },
    sort: [{ key: "units", direction: "desc" }],
    limit: 20,
  },
  title: "Заказы",
  kind: "pivot",
  question: "Сколько?",
} as Answer;
it("fills source, metrics, dimensions, period, filters, sorting and view without mutating the answer", () => {
  const draft = answerDraft(answer)!;
  expect(draft).toEqual({ query: answer.query, name: "Заказы", kind: "pivot" });
  draft.query.metrics.push("other");
  expect(answer.query?.metrics).toEqual(["units"]);
});
it("never opens a query accompanied by a problem or incomplete job", () => {
  expect(answerDraft({ ...answer, problem: "Нет права" })).toBeNull();
  expect(
    answerDraft({ ...answer, job: { ...answer.job, status: "failed" } }),
  ).toBeNull();
});
it("keeps transfers private to the viewer", () => {
  const path = transferAnswer("tenant:one", answer)!;
  window.history.replaceState({}, "", path);
  expect(readAnswer("tenant:one")).toEqual(answerDraft(answer));
  expect(readAnswer("tenant:two")).toBeNull();
});
it("stores at most ten distinct questions per viewer", () => {
  for (let i = 0; i < 12; i++) remember("tenant:one", `Вопрос ${i}`);
  remember("tenant:one", "Вопрос 5");
  expect(history("tenant:one")).toHaveLength(10);
  expect(history("tenant:one")[0]).toBe("Вопрос 5");
  expect(history("tenant:two")).toEqual([]);
});
it("extracts only text after the command colon", () => {
  expect(commandQuestion("Спросить данные:  Выручка WB? ")).toBe("Выручка WB?");
  expect(commandQuestion("Спросить данные")).toBe("");
});
