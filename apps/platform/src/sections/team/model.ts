import type { components } from "../../api/schema";
export type Person = components["schemas"]["TeamPerson"];
export type Tab = "people" | "workload" | "processes" | "knowledge" | "chats";
export const teamKey = ["platform", "team"] as const;
export function filterPeople(items: Person[], q: string) {
  const term = q.trim().toLocaleLowerCase("ru");
  return items.filter((p) =>
    [p.name, ...p.role_names, ...p.responsibilities]
      .join(" ")
      .toLocaleLowerCase("ru")
      .includes(term),
  );
}
export function monday(value: string) {
  const day = new Date(`${value}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() - ((day.getUTCDay() + 6) % 7));
  return day.toISOString().slice(0, 10);
}
export function references(text: string) {
  const pattern =
    /@?\[([^\]\n]{1,200})\]\((employee:|\/tasks\/|\/products\/)([A-Za-z0-9_:-]{1,100})\)/g;
  return [...text.matchAll(pattern)].map((m) => ({
    raw: m[0],
    label: m[1],
    kind:
      m[2] === "employee:"
        ? ("employee" as const)
        : m[2] === "/tasks/"
          ? ("task" as const)
          : ("product" as const),
    id: m[3],
    index: m.index,
  }));
}
