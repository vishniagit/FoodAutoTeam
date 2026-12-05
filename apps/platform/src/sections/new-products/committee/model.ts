import type { components } from "../../../api/schema";
import { ak12 as t } from "../../../i18n/ak12";

export type Schema = components["schemas"];
export type Policy = Schema["Policy"];
export type Criterion = keyof typeof t.criteria;
export type Action = Schema["MeetingAction"]["action"];
export type Outcome = NonNullable<Schema["CommitteeFinalize"]["outcome"]>;

export const criteria = Object.keys(t.criteria) as Criterion[];
export const committeeKey = ["platform", "committee"] as const;
const base = "/new-products?tab=committee";

export function committeePath(params: Record<string, string> = {}) {
  return [base, new URLSearchParams(params).toString()]
    .filter(Boolean)
    .join("&");
}

export const ticket = (version: number) => ({
  expected_version: version,
  request_key: crypto.randomUUID(),
});

export function localDate(value: string, zone: string) {
  const fields = new Intl.DateTimeFormat("sv-SE", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(new Date(value));
  const part = (type: string) =>
    fields.find((field) => field.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

export function meetingDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? t.timeNotSet : `${new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Europe/Moscow",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed)} МСК`;
}

export function inputInstant(local: string, zone: string) {
  const offset = zone === "Europe/Moscow" ? "+03:00" : "Z";
  return `${local}:00${offset}`;
}

export function state(value: string) {
  return t.states[value as keyof typeof t.states] ?? value;
}

export function labelForChannel(value: string) {
  return t.channels[value as keyof typeof t.channels] ?? value;
}

export function validPolicy(policy: Policy) {
  const seats = policy.members ?? [];
  const voting = seats.filter((seat) => seat.voting);
  const chairs = seats.filter((seat) => seat.chair);
  return (
    seats.length > 0 &&
    chairs.length === 1 &&
    chairs[0].voting &&
    (policy.quorum ?? 0) >= 1 &&
    (policy.quorum ?? 0) <= voting.length &&
    (policy.introduce_at ?? 0) > (policy.rework_at ?? 0) &&
    criteria.reduce(
      (sum, criterion) => sum + (policy.weights?.[criterion] ?? 0),
      0,
    ) === 100
  );
}
