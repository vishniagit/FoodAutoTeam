import type { components } from "../../api/schema";
import { pp1 } from "../../i18n/pp1";

type Schemas = components["schemas"];
export type SupplierCandidate = Schemas["SupplierCandidate"];
export type SupplierEvidence = Schemas["SupplierEvidence"];
export type SupplierRun = Schemas["SupplierRun"];
export type SupplierWorkspace = Schemas["SupplierWorkspace"];
export type SupplierBrief = SupplierWorkspace["briefs"][number];
export type PublicBrief = Schemas["SupplierPublicBrief"];
export type InternalBrief = Schemas["SupplierInternalBrief"];

export function activeRun(status?: SupplierRun["status"]) {
  return status === "queued" || status === "running";
}

export function currentRun(run: SupplierRun, workspace: SupplierWorkspace) {
  return run.idea_version === workspace.idea_version &&
    workspace.briefs.some((brief) => brief.id === run.brief_id && brief.status === "confirmed");
}

export function fieldValues(candidate: SupplierCandidate, field: SupplierEvidence["field"], label?: string) {
  return [...new Set(candidate.evidence.filter((entry) => entry.field === field)
    .flatMap((entry) => (entry.value ? [withoutLabel(entry.value, label)] : [])))];
}

/** Values sometimes repeat the column name («Минимальная партия: 1 500 шт.»); the column already says it. */
export function withoutLabel(value: string, label?: string) {
  if (!label) return value;
  const prefix = label.trim().toLocaleLowerCase("ru");
  const text = value.trimStart();
  if (!text.toLocaleLowerCase("ru").startsWith(prefix)) return value;
  const rest = text.slice(prefix.length).replace(/^\s*[:—–-]\s*/, "");
  return rest && rest !== text.slice(prefix.length) ? rest : value;
}

export function candidateKind(candidate: SupplierCandidate) {
  const kinds = fieldValues(candidate, "kind").join(" ").toLocaleLowerCase("ru");
  if (/стм|контрактн/.test(kinds)) return "stm";
  if (/производ|завод|фабрик/.test(kinds)) return "manufacturer";
  return "unknown";
}

export function candidateMatches(
  candidate: SupplierCandidate, kind: string, country: string, status: string, picked: ReadonlySet<string>,
) {
  return (kind === "all" || candidateKind(candidate) === kind) &&
    (country === "all" || fieldValues(candidate, "country").includes(country)) &&
    (status === "all" || (status === "picked" ? picked.has(candidate.id) : candidate.status === status));
}

export function selection(candidates: SupplierCandidate[], ids: ReadonlySet<string>) {
  return candidates.filter((candidate) => ids.has(candidate.id) && candidate.status === "verified")
    .map((candidate) => ({ candidate_id: candidate.id, candidate_version: candidate.version }));
}

export const reviewOptions = (["verified", "rejected", "clarify"] as const)
  .map((value) => ({ value, label: pp1.reviewState[value] }));
