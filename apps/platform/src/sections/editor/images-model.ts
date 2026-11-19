import type { components } from "../../api/schema";
import { parseInstant } from "../../ui/AiProgress";
import type { CardKind } from "./images-copy";

export type ImageJob = components["schemas"]["StudioImageJob"];
export type EditorProduct = components["schemas"]["EditorProduct"];
export type ProductFilter = "all" | "without" | "recent";

export const KINDS: CardKind[] = ["hero", "features", "lifestyle"];
export const isKind = (value: string | null | undefined): value is CardKind =>
  KINDS.includes(value as CardKind);
export const activeJob = (job: Pick<ImageJob, "status">) =>
  job.status === "queued" || job.status === "running";

/**
 * The server lists active work running first, then the queue oldest first.
 * Position 0 is the running job; queued jobs get 1, 2, … after it (one run at a time).
 */
export function queue(items: readonly ImageJob[]) {
  const active = items.filter(activeJob);
  const running = active.filter((job) => job.status === "running");
  const waiting = active
    .filter((job) => job.status === "queued")
    .sort((a, b) => (a.created_at ?? "").localeCompare(b.created_at ?? ""));
  const ordered = [...running, ...waiting];
  return ordered.map((job, index) => ({
    job,
    position: running.length ? index : index + 1,
  }));
}

/** Position of one job in the shared queue: 0 = running now, null = not waiting. */
export function queuePosition(items: readonly ImageJob[], id: string) {
  return queue(items).find((entry) => entry.job.id === id)?.position ?? null;
}

export function jobSince(job: Pick<ImageJob, "created_at">) {
  if (!job.created_at) return null;
  const value = parseInstant(job.created_at);
  return Number.isFinite(value) ? value : null;
}

/** Recent finished and failed work for the gallery (active work is shown in the queue). */
export const galleryItems = (items: readonly ImageJob[], limit = 6) =>
  items.filter((job) => !activeJob(job)).slice(0, limit);

export function productQuery(filter: ProductFilter, category: string) {
  return {
    without_images: filter === "without",
    recent: filter === "recent",
    category: category === "all" ? "" : category,
  };
}
