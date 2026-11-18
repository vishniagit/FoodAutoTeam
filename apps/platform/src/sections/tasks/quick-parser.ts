import type { Repeat } from "./RepeatFields";
import { compactCopy as t } from "./copy";
export type Person = {
  id: string;
  name: string;
  roles?: string[];
  is_self?: boolean;
};
export type Product = { id: string; code: string; name: string };
export type Token = {
  start: number;
  end: number;
  text: string;
  label: string;
  kind: string;
};
const moscowDayFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Moscow",
});
export function todayMoscow(now = new Date()) {
  return moscowDayFormat.format(now);
}
export function addDays(day: string, days: number) {
  const date = new Date(day + "T12:00:00Z");
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
const months = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
];
const weekdays = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];
export function parseQuick(
  input: string,
  people: Person[] = [],
  products: Product[] = [],
  now = new Date(),
) {
  const tokens: Token[] = [],
    errors: string[] = [];
  const today = todayMoscow(now);
  let repeat: Repeat | null = null;
  const recurring =
    /(?:^|\s)(каждый день|по будням|каждую неделю|каждый понедельник|каждый вторник|каждую среду|каждый четверг|каждую пятницу|каждую субботу|каждое воскресенье)(?=\s|$)/iu.exec(
      input,
    );
  if (recurring) {
    const phrase = recurring[1].toLocaleLowerCase("ru");
    const phrases = [
      "каждый понедельник",
      "каждый вторник",
      "каждую среду",
      "каждый четверг",
      "каждую пятницу",
      "каждую субботу",
      "каждое воскресенье",
    ];
    repeat = {
      every:
        phrase === "каждый день"
          ? "day"
          : phrase === "по будням"
            ? "workday"
            : "week",
      weekday: Math.max(0, phrases.indexOf(phrase)),
      weekdays: [Math.max(0, phrases.indexOf(phrase))],
    };
    const start = recurring.index + recurring[0].indexOf(recurring[1]);
    tokens.push({
      start,
      end: start + recurring[1].length,
      text: recurring[1],
      label: recurring[1],
      kind: "repeat",
    });
  }
  let due_on: string | null = null,
    assignee: Person | undefined,
    product: Product | undefined;
  let priority: "normal" | "high" = "normal";
  const labels: string[] = [];
  const pattern =
    /(^|\s)(послезавтра|сегодня|завтра|через\s+\d+\s+(?:дней|дня|день)|\d{1,2}\.\d{1,2}(?:\.\d{4})?|\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)|пн|вт|ср|чт|пт|сб|вс|@[\p{L}\p{N}_.-]+|!высокий|!{1,3}|[#+][\p{L}\p{N}_.-]+|\$[\p{L}\p{N}_.-]+)(?=\s|$|[,;])/giu;
  for (const m of input.matchAll(pattern)) {
    const text = m[2],
      value = text.toLocaleLowerCase("ru"),
      start = m.index! + m[1].length;
    let kind = "",
      label = "";
    if (value.startsWith("@")) {
      const name = value.slice(1);
      const matches = people.filter(
        (p) =>
          p.name.toLocaleLowerCase("ru").split(/\s+/).includes(name) ||
          p.name.toLocaleLowerCase("ru") === name ||
          p.id.toLowerCase() === name,
      );
      if (matches.length !== 1) {
        errors.push(t.unknownPerson);
        continue;
      }
      assignee = matches[0];
      kind = "assignee";
      label = assignee.name;
    } else if (value.startsWith("$")) {
      const matches = products.filter(
        (p) => p.code.toLocaleLowerCase("ru") === value.slice(1),
      );
      if (matches.length !== 1) {
        errors.push(t.unknownProduct);
        continue;
      }
      product = matches[0];
      kind = "product";
      label = product.code;
    } else if (
      value.startsWith("#") &&
      products.some((p) => p.code.toLocaleLowerCase("ru") === value.slice(1))
    ) {
      product = products.find(
        (p) => p.code.toLocaleLowerCase("ru") === value.slice(1),
      );
      kind = "product";
      label = product!.code;
    } else if (value.startsWith("#") || value.startsWith("+")) {
      labels.push(text.slice(1));
      kind = "label";
      label = text;
    } else if (value.startsWith("!")) {
      priority = "high";
      kind = "priority";
      label = t.high;
    } else {
      let parsed: string | null = null;
      if (["сегодня", "завтра", "послезавтра"].includes(value))
        parsed = addDays(
          today,
          ["сегодня", "завтра", "послезавтра"].indexOf(value),
        );
      else if (value.startsWith("через")) {
        const days = Number(value.match(/\d+/)![0]);
        if (days <= 365) parsed = addDays(today, days);
      } else if (weekdays.includes(value)) {
        const day = new Date(today + "T12:00:00Z").getUTCDay();
        parsed = addDays(today, (weekdays.indexOf(value) - day + 7) % 7 || 7);
      } else {
        const dotted = value.includes(".");
        const parts = dotted
          ? value.split(".").map(Number)
          : [
              Number(value.split(" ")[0]),
              months.indexOf(value.split(" ")[1]) + 1,
            ];
        const year = parts[2] || Number(today.slice(0, 4));
        const candidate = `${year}-${String(parts[1]).padStart(2, "0")}-${String(parts[0]).padStart(2, "0")}`;
        if (
          !Number.isNaN(Date.parse(candidate + "T12:00:00Z")) &&
          new Date(candidate + "T12:00:00Z").toISOString().slice(0, 10) ===
            candidate
        ) {
          parsed =
            candidate < today && !parts[2]
              ? `${year + 1}${candidate.slice(4)}`
              : candidate;
        }
      }
      if (!parsed || parsed < today || parsed > addDays(today, 365)) {
        errors.push(t.invalidDate);
        continue;
      }
      due_on = parsed;
      kind = "due";
      label = new Intl.DateTimeFormat("ru-RU", {
        day: "numeric",
        month: "long",
        timeZone: "UTC",
      }).format(new Date(parsed + "T12:00:00Z"));
    }
    tokens.push({ start, end: start + text.length, text, label, kind });
  }
  let title = input;
  for (const token of [...tokens].sort((a, b) => b.start - a.start))
    title = title.slice(0, token.start) + title.slice(token.end);
  return {
    repeat,
    title: title.replace(/\s+/g, " ").trim(),
    due_on,
    assignee,
    product,
    priority,
    labels: [...new Set(labels)],
    tokens,
    errors: [...new Set(errors)],
  };
}
