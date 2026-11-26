import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import AIReview from "./AIReview";
import { fieldsText, parseFields } from "./AIColumnFields";
import { parseCell, valueType, type Column, type Run } from "./model";
import { guides, searchGuides } from "../../help/content";
import { tablesArticle } from "../../help/tables-article";

const column = (key: string, type: Column["type"], config = {}): Column => ({
  id: "c-" + key,
  key,
  title: key === "tone" ? "Тональность" : "Отзыв",
  type,
  config,
  position: 0,
  width: 160,
  hidden: false,
  version: 1,
});
const run = (
  id: string,
  value: string,
  confidence: string,
  status = "done",
): Run => ({
  id,
  row_id: "r-" + id,
  column_id: "c-tone",
  status,
  output: { value, confidence, reason: "По тексту" },
  error: status === "failed" ? "Ответ не из списка" : null,
  job_id: null,
  prompt_hash: "h",
  created_at: "2026-11-18T10:00:00Z",
  finished_at: null,
  row_name: "Отзыв " + id,
});

describe("T21 AI columns", () => {
  it("stores AI values by kind", () => {
    const tags = column("tone", "ai", {
      kind: "tags",
      choices: ["Вкус", "Упаковка"],
    });
    expect(valueType(tags)).toBe("multiselect");
    expect(parseCell(tags, "Вкус, Упаковка")).toEqual(["Вкус", "Упаковка"]);
    expect(() => parseCell(tags, "Цена")).toThrow();
    expect(valueType(column("tone", "ai", { kind: "score" }))).toBe("number");
    expect(valueType(column("tone", "ai", { result_type: "json" }))).toBe(
      "json",
    );
    expect(valueType(column("text", "text"))).toBe("text");
  });

  it("round-trips extract fields typed one per line", () => {
    const fields = parseFields(
      "weight | Вес, г | number\ntaste | Вкус | select | Сладкий, Солёный\n\nbrand",
    );
    expect(fields).toEqual([
      { key: "weight", title: "Вес, г", type: "number" },
      {
        key: "taste",
        title: "Вкус",
        type: "select",
        choices: ["Сладкий", "Солёный"],
      },
      { key: "brand", title: "brand", type: "text" },
    ]);
    expect(parseFields(fieldsText(fields))).toEqual(fields);
  });

  it("review shows confidence, reason, failures and decides in bulk", () => {
    const decide = vi.fn();
    render(
      <AIReview
        columns={[
          column("text", "text"),
          column("tone", "ai", { kind: "classify" }),
        ]}
        runs={[
          run("1", "Негатив", "high"),
          run("2", "Позитив", "low"),
          run("3", "x", "high", "failed"),
        ]}
        rows={[]}
        writable
        busy={false}
        decide={decide}
      />,
    );
    expect(screen.getAllByTestId("ai-proposal")).toHaveLength(2);
    expect(screen.getByText("высокая")).toBeTruthy();
    expect(screen.getByText("Ответ не из списка")).toBeTruthy();
    fireEvent.click(screen.getByText(/Принять все высокой уверенности/));
    expect(decide).toHaveBeenCalledWith(
      { filter: { column: undefined, confidence: "high" } },
      "accepted",
    );
    fireEvent.click(screen.getByText(/Отклонить показанные/));
    expect(decide).toHaveBeenLastCalledWith(
      { run_ids: ["1", "2"] },
      "rejected",
    );
  });

  it("read-only reviewers see proposals without decision buttons", () => {
    render(
      <AIReview
        columns={[column("tone", "ai")]}
        runs={[run("1", "Негатив", "high")]}
        rows={[]}
        writable={false}
        busy={false}
        decide={vi.fn()}
      />,
    );
    expect(screen.queryByText(/Принять/)).toBeNull();
  });
});

describe("help article «ИИ-таблицы: как пользоваться»", () => {
  it("is attached to the tables guide, searchable and re-shows the tour", () => {
    const guide = guides.find((g) => g.id === "tables");
    expect(guide?.article?.sections).toEqual(tablesArticle.sections);
    expect(guide?.version).toBe(2);
    expect(
      searchGuides(guides, "маскируются").length +
        searchGuides(guides, "Телефоны, e-mail").length,
    ).toBeGreaterThan(0);
    expect(
      searchGuides(guides, "Проверить на 5 строках").map((g) => g.id),
    ).toContain("tables");
    const headings = tablesArticle.sections.map((s) => s.heading);
    expect(headings).toEqual(
      expect.arrayContaining([
        "Как запустить ИИ",
        "Проверка предложений",
        "Что ИИ не делает",
        "Данные и приватность",
        "Лимиты",
      ]),
    );
  });
});
