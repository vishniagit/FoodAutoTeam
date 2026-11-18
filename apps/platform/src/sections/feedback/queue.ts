import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { f } from "./copy";
import { jobReply, type Item, type Job, type Reply } from "./model";
export type QueueEntry = {
  item: Item;
  status: string;
  job?: Job;
  error?: string;
};
const key = (id: string) => ["platform", "feedback", "draft", id];
export function useDraftQueue(accept: (item: Item, reply: Reply) => void) {
  const client = useQueryClient();
  const [entries, setEntries] = useState<QueueEntry[]>([]);
  const [running, setRunning] = useState(false);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const current = entries.find(
    (e) => e.job && ["queued", "running"].includes(e.status),
  );
  const live = useQuery({
    queryKey: key(current?.job?.id ?? ""),
    enabled: Boolean(current?.job),
    queryFn: () =>
      result(
        api.GET("/v3/feedback/drafts/{job_id}", {
          params: { path: { job_id: current!.job!.id } },
        }),
      ),
    refetchInterval: current ? 2000 : false,
  });
  async function start(items: Item[]) {
    items = items.slice(0, 50);
    if (controller.current || !items.length) return;
    const control = new AbortController();
    controller.current = control;
    setRunning(true);
    setStartedAt(Date.now());
    setEntries(items.map((item) => ({ item, status: "waiting" })));
    const update = (item: Item, value: Partial<QueueEntry>) =>
      setEntries((rows) =>
        rows.map((e) => (e.item.id === item.id ? { ...e, ...value } : e)),
      );
    try {
      const batch = await result(api.POST("/v3/feedback/drafts/batch", {
        signal: control.signal,
        body: { ids: items.map(item => item.id), request_key: crypto.randomUUID() },
      }));
      setEntries(items.map((item, index) => ({ item, status: batch.items[index].status, job: batch.items[index] })));
      for (const item of items) {
        if (control.signal.aborted) break;
        update(item, { status: "starting" });
        try {
          let job = batch.items[items.indexOf(item)];
          update(item, { status: job.status, job });
          while (["queued", "running"].includes(job.status)) {
            await new Promise<void>((resolve) => {
              const finish = () => {
                clearTimeout(timer);
                control.signal.removeEventListener("abort", finish);
                resolve();
              };
              const timer = setTimeout(finish, 1500);
              control.signal.addEventListener("abort", finish, { once: true });
            });
            if (control.signal.aborted) break;
            job = await client.fetchQuery({
              queryKey: key(job.id),
              staleTime: 0,
              queryFn: () =>
                result(
                  api.GET("/v3/feedback/drafts/{job_id}", {
                    params: { path: { job_id: job.id } },
                    signal: control.signal,
                  }),
                ),
            });
            update(item, { status: job.status, job });
          }
          if (control.signal.aborted) break;
          const text = jobReply(job);
          if (text)
            accept(item, {
              text,
              reviewed: false,
              version: item.version,
              missing: Array.isArray(job.result?.missing)
                ? job.result.missing.filter(
                    (v): v is string => typeof v === "string",
                  )
                : [],
            });
          else update(item, { status: "failed", error: job.error ?? f.failed });
        } catch {
          if (!control.signal.aborted)
            update(item, { status: "failed", error: f.failed });
        }
      }
    } catch (error) {
      if (!control.signal.aborted) setEntries(rows => rows.map(e => ({ ...e, status: "failed", error: error instanceof Error ? error.message : f.failed })));
    } finally {
      if (control.signal.aborted)
        setEntries((rows) =>
          rows.map((e) =>
            ["waiting", "starting", "queued", "running"].includes(e.status)
              ? { ...e, status: "cancelled" }
              : e,
          ),
        );
      controller.current = null;
      setRunning(false);
    }
  }
  return {
    entries: entries.map((e) =>
      e.item.id === current?.item.id && live.data
        ? { ...e, status: live.data.status, job: live.data }
        : e,
    ),
    running,
    startedAt,
    start,
    stop: () => controller.current?.abort(),
  };
}
