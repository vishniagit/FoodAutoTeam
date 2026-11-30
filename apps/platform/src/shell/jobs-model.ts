import type { components } from "../api/schema";

/**
 * V25 background queue. Labels and result addresses come from the API
 * (`services/platform_jobs.py` — the one shared map of task codes and sync
 * kinds); this module only turns states and times into words.
 */
export type JobItem = components["schemas"]["JobItem"];
export type JobQueue = components["schemas"]["JobQueue"];
export const jobsKey = ["platform", "jobs"] as const;

export function jobsPollInterval(open: boolean, active: number) {
  if (active > 0) return 4_000;
  return open ? 15_000 : 120_000;
}

export const jobCopy = {
  title: "Фоновая очередь",
  description:
    "Что сейчас делают ИИ и загрузки данных. Готовый результат открывается по ссылке; если вы ушли со страницы, придёт уведомление в колокольчик.",
  active: "Сейчас",
  recent: "Готово недавно",
  empty:
    "Сейчас ничего не выполняется. Здесь появятся задания ИИ, генерация изображений и загрузки данных площадок.",
  open: "Открыть результат",
  queued: "В очереди",
  running: "Идёт",
  done: "Готово",
  failed: "Ошибка",
  badge: (n: number) =>
    n === 0
      ? "Фоновая очередь: активных задач нет"
      : `Фоновая очередь: активных задач — ${n}`,
  toastDone: (title: string) => `Готово: ${title}`,
  toastFailed: (title: string) => `Ошибка: ${title}`,
  error: "Не удалось загрузить очередь",
  retry: "Повторить",
};

/** «45 с», «2:05», «1 ч 05 мин». */
export function elapsed(ms: number) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds} с`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
  return `${Math.floor(minutes / 60)} ч ${String(minutes % 60).padStart(2, "0")} мин`;
}

const time = (value: string | null | undefined) =>
  value ? new Date(value).getTime() : null;

/** The state line: «В очереди · 0:45», «Идёт · 1:20», «Готово · за 21 с», «Ошибка». */
export function stateText(job: JobItem, now: number) {
  const created = time(job.created_at),
    started = time(job.started_at),
    finished = time(job.finished_at);
  if (job.status === "queued")
    return created ? `${jobCopy.queued} · ${elapsed(now - created)}` : jobCopy.queued;
  if (job.status === "running") {
    const from = started ?? created;
    return from ? `${jobCopy.running} · ${elapsed(now - from)}` : jobCopy.running;
  }
  if (job.status === "done")
    return finished && created && finished >= created && job.source === "ai"
      ? `${jobCopy.done} · за ${elapsed(finished - created)}`
      : jobCopy.done;
  return jobCopy.failed;
}

export const isActive = (job: JobItem) =>
  job.status === "queued" || job.status === "running";

/** Jobs that were in progress in the previous poll and have now finished. */
export function newlyFinished(previous: JobItem[] | undefined, next: JobItem[]) {
  if (!previous) return [];
  const before = new Map(previous.map((job) => [`${job.source}:${job.id}`, job]));
  return next.filter((job) => {
    const old = before.get(`${job.source}:${job.id}`);
    return old && isActive(old) && !isActive(job);
  });
}

/** Is the person looking at the page where this job's result appears? */
export function onResultPage(job: JobItem, location: { pathname: string; search: string }) {
  if (!job.page) return false;
  const target = new URL(job.page, "https://platform.invalid");
  if (target.pathname !== location.pathname) return false;
  const tab = target.searchParams.get("tab");
  return !tab || new URLSearchParams(location.search).get("tab") === tab;
}
