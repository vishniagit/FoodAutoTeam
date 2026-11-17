import type { components } from "../../api/schema";
import { s } from "./status-copy";

export type StatusChange = components["schemas"]["StatusChange"];
export type OffStatus = "paused" | "archived";
export type Target = { id: string; name: string; status?: string };
export type StatusForm = {
  status: OffStatus;
  reason: string;
  note: string;
  resume_on: string;
};
export const isOff = (status: string) =>
  status === "paused" || status === "archived";
export const canChangeStatus = (permissions: string[]) =>
  permissions.includes("catalog.write");
export function statusFilter(value: string | null) {
  return s.filters.find((option) => option.value === value)?.value === "all"
    ? ""
    : s.filters.find((option) => option.value === value)?.value;
}
export function moscowToday(now = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  return ["year", "month", "day"]
    .map((part) => parts.find((p) => p.type === part)!.value)
    .join("-");
}
export function quickDate(option: number, today = moscowToday()) {
  const date = new Date(`${today}T12:00:00Z`);
  if (option === 0) date.setUTCDate(date.getUTCDate() + 14);
  else {
    const day = date.getUTCDate();
    date.setUTCDate(1);
    date.setUTCMonth(date.getUTCMonth() + (option === 1 ? 1 : 3));
    const last = new Date(
      Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0),
    ).getUTCDate();
    date.setUTCDate(Math.min(day, last));
  }
  return date.toISOString().slice(0, 10);
}
export function validateStatus(
  form: StatusForm,
  reasons: string[],
  today = moscowToday(),
): string | null {
  if (!reasons.includes(form.reason)) return s.requiredReason;
  if (form.reason === "other" && !form.note.trim()) return s.requiredNote;
  if (form.note.length > 500) return s.longNote;
  if (form.status === "paused" && form.resume_on) {
    const value = new Date(`${form.resume_on}T12:00:00Z`);
    if (
      !/^\d{4}-\d{2}-\d{2}$/.test(form.resume_on) ||
      Number.isNaN(value.getTime()) ||
      value.toISOString().slice(0, 10) !== form.resume_on
    )
      return s.invalidDate;
    if (form.resume_on < today) return s.past;
  }
  return null;
}
