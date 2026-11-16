import type { components } from "../../api/schema";
import type { Kind, Query } from "../reports/model";
export type Answer = components["schemas"]["AskResult"];
export const viewerKey = (me: { tenant_id: string; id: string }) =>
  `${me.tenant_id}:${me.id}`;
export function remember(owner: string, question: string) {
  const values = [
    question,
    ...history(owner).filter((v) => v !== question),
  ].slice(0, 10);
  try {
    localStorage.setItem(
      `slimteam.a9.questions.${owner}`,
      JSON.stringify(values),
    );
  } catch {
    /* Local convenience only. */
  }
  return values;
}
export function history(owner: string): string[] {
  try {
    const value: unknown = JSON.parse(
      localStorage.getItem(`slimteam.a9.questions.${owner}`) ?? "[]",
    );
    return Array.isArray(value)
      ? value
          .filter((v): v is string => typeof v === "string" && v.length <= 2000)
          .slice(0, 10)
      : [];
  } catch {
    return [];
  }
}
export type Draft = { query: Query; name: string; kind: Kind };
export function answerDraft(answer: Answer): Draft | null {
  if (answer.problem || !answer.query || answer.job.status !== "done")
    return null;
  const kind = ["table", "pivot", "bar", "line", "kpi", "waterfall"].includes(
    answer.kind ?? "",
  )
    ? (answer.kind as Kind)
    : "table";
  return {
    query: structuredClone(answer.query),
    name: answer.title || answer.question,
    kind,
  };
}
export function transferAnswer(owner: string, answer: Answer) {
  const draft = answerDraft(answer);
  if (!draft) return null;
  try {
    const token = crypto.randomUUID();
    sessionStorage.setItem(
      `slimteam.a9.draft.${owner}`,
      JSON.stringify({ token, draft, at: Date.now() }),
    );
    return `/reports?tab=builder&answer=${token}`;
  } catch {
    return null;
  }
}
export function readAnswer(owner: string): Draft | null {
  try {
    const value = JSON.parse(
      sessionStorage.getItem(`slimteam.a9.draft.${owner}`) ?? "null",
    );
    if (
      !value ||
      value.token !== new URLSearchParams(location.search).get("answer") ||
      Date.now() - value.at > 600_000
    )
      return null;
    return value.draft;
  } catch {
    return null;
  }
}
export function commandQuestion(text: string) {
  const match = text.match(/^Спросить данные\s*:\s*(.+)$/i);
  return match?.[1].trim() ?? "";
}
