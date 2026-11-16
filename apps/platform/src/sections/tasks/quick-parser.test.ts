import { describe, expect, it } from "vitest";
import { addDays, parseQuick, todayMoscow } from "./quick-parser";
const now = new Date("2026-11-16T10:00:00Z"); // Monday, Moscow.
const people = [
  { id: "ivan", name: "Иван Петров", roles: ["marketplace_manager"] },
  { id: "anna", name: "Анна Иванова" },
];
const products = [{ id: "sku", code: "ABC-1", name: "Гранола" }];
const parse = (s: string, instant = now) =>
  parseQuick(s, people, products, instant);
describe("Moscow quick entry", () => {
  it.each([
    ["сегодня", "2026-11-16"],
    ["завтра", "2026-11-17"],
    ["послезавтра", "2026-11-18"],
    ["пн", "2026-11-23"],
    ["вт", "2026-11-17"],
    ["ср", "2026-11-18"],
    ["чт", "2026-11-19"],
    ["пт", "2026-11-20"],
    ["сб", "2026-11-21"],
    ["вс", "2026-11-22"],
    ["через 1 день", "2026-11-17"],
    ["через 2 дня", "2026-11-18"],
    ["через 3 дня", "2026-11-19"],
    ["через 10 дней", "2026-11-26"],
    ["через 0 дней", "2026-11-16"],
    ["25.11", "2026-11-25"],
    ["25 ноября", "2026-11-25"],
    ["1 декабря", "2026-12-01"],
    ["5.1", "2027-01-05"],
    ["25.11.2026", "2026-11-25"],
    ["СЕГОДНЯ", "2026-11-16"],
    ["ЗАВТРА", "2026-11-17"],
    ["31 декабря", "2026-12-31"],
    ["1 января", "2027-01-01"],
  ])("recognizes %s", (phrase, due) => {
    expect(parse("Проверить " + phrase)).toMatchObject({
      title: "Проверить",
      due_on: due,
      errors: [],
    });
  });
  it.each(["!", "!!", "!!!", "!высокий", "!ВЫСОКИЙ"])(
    "recognizes priority %s",
    (phrase) =>
      expect(parse("Проверить " + phrase)).toMatchObject({
        title: "Проверить",
        priority: "high",
      }),
  );
  it("uses Moscow midnight, rather than the UTC date", () => {
    expect(
      parse("Проверить завтра", new Date("2026-11-15T20:59:59Z")).due_on,
    ).toBe("2026-11-16");
    expect(
      parse("Проверить завтра", new Date("2026-11-15T21:00:00Z")).due_on,
    ).toBe("2026-11-17");
    expect(todayMoscow(new Date("2026-12-31T21:00:00Z"))).toBe("2027-01-01");
  });
  it("extracts all fields and removes just the recognized ranges", () =>
    expect(
      parse("Проверить фото завтра @Иван !! #карточки $abc-1"),
    ).toMatchObject({
      title: "Проверить фото",
      due_on: "2026-11-17",
      assignee: people[0],
      product: products[0],
      priority: "high",
      labels: ["карточки"],
      errors: [],
    }));
  it("leaves unknown people in the title and reports the error", () =>
    expect(parse("Проверить @никто")).toMatchObject({
      title: "Проверить @никто",
      errors: [expect.any(String)],
    }));
  it("leaves unknown products in the title", () =>
    expect(parse("Проверить $missing")).toMatchObject({
      title: "Проверить $missing",
      errors: [expect.any(String)],
    }));
  it("requires disambiguation for repeated first names", () =>
    expect(
      parseQuick(
        "Фото @Иван",
        [...people, { id: "other", name: "Иван Сидоров" }],
        [],
        now,
      ).assignee,
    ).toBeUndefined());
  it.each(["31.11", "32.12", "0.12", "25.13", "1.1.2026"])(
    "rejects invalid or past explicit dates: %s",
    (phrase) => expect(parse("Проверить " + phrase).errors).not.toHaveLength(0),
  );
  it("does not strip dates and exclamation marks embedded in words", () =>
    expect(parse("Модель25.11 исправить!")).toMatchObject({
      title: "Модель25.11 исправить!",
      due_on: null,
      priority: "normal",
    }));
  it("deduplicates labels and preserves their case", () =>
    expect(parse("Фото #Дизайн #Дизайн #WB").labels).toEqual(["Дизайн", "WB"]));
  it("uses the last explicit deadline", () =>
    expect(parse("Фото сегодня завтра")).toMatchObject({
      title: "Фото",
      due_on: "2026-11-17",
    }));
  it("handles leap day", () =>
    expect(
      parse("Фото 29 февраля", new Date("2028-02-01T10:00:00Z")).due_on,
    ).toBe("2028-02-29"));
  it("does not introduce a deadline if none was specified", () =>
    expect(parse("Проверить карточку")).toMatchObject({
      title: "Проверить карточку",
      due_on: null,
    }));
  it("handles empty input", () =>
    expect(parse("")).toMatchObject({ title: "", tokens: [], errors: [] }));
  it("crosses month and year boundaries", () =>
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01"));
});

it("accepts the T1 product, weekday and priority syntax together", () => {
  const value = parseQuick(
    "Проверить карточку пт @Иван !высокий #abc-1",
    [{ id: "ivan", name: "Иван" }],
    [{ id: "sku", code: "abc-1", name: "Товар" }],
    new Date("2026-11-16T12:00:00Z"),
  );
  expect(value).toMatchObject({
    title: "Проверить карточку",
    due_on: "2026-11-20",
    product: { id: "sku" },
    priority: "high",
    assignee: { id: "ivan" },
    errors: [],
  });
});
