import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, Clock3, LoaderCircle, OctagonAlert } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import { Button, EmptyState, Skeleton } from "../ui/primitives";
import { AttentionMark } from "../ui/Attention";
import { result } from "./model";
import { notificationKey } from "./notification-model";
import {
  isActive,
  jobCopy as t,
  jobsKey,
  jobsPollInterval,
  newlyFinished,
  onResultPage,
  stateText,
  type JobItem,
} from "./jobs-model";
import "./jobs.css";

/**
 * Polls fast while work runs. When a job finishes on the page that shows its result, its
 * bell notice is marked read at once; otherwise a toast offers the result and
 * the bell keeps the notice.
 */
export function useJobs(open: boolean, go: (path: string) => void) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: jobsKey,
    queryFn: ({ signal }) => result(api.GET("/v3/jobs", { signal })),
    refetchInterval: ({ state }) => jobsPollInterval(open, state.data?.active ?? 0),
  });
  useEffect(() => {
    if (open) void client.invalidateQueries({ queryKey: jobsKey }, { cancelRefetch: false });
  }, [client, open]);
  const previous = useRef<JobItem[] | undefined>(undefined);
  useEffect(() => {
    const items = query.data?.items;
    if (!items) return;
    const finished = newlyFinished(previous.current, items);
    previous.current = items;
    if (!finished.length) return;
    const here = { pathname: location.pathname, search: location.search };
    const seen = finished.filter(
      (job) => job.notice_id && onResultPage(job, here) && document.visibilityState === "visible",
    );
    if (seen.length)
      void api
        .POST("/notifications/inbox/read", {
          body: { items: seen.map((job) => ({ id: job.notice_id!, seen_event_count: 1 })) },
        })
        .catch(() => undefined)
        .finally(() => void client.invalidateQueries({ queryKey: notificationKey }));
    for (const job of finished) {
      if (seen.includes(job) || job.source === "sync") continue;
      const href = job.href;
      const options = href ? { action: { label: t.open, onClick: () => go(href) } } : undefined;
      if (job.status === "failed") toast.error(t.toastFailed(job.result_title), { description: job.error ?? undefined, ...options });
      else toast.success(t.toastDone(job.result_title), options);
    }
    void client.invalidateQueries({ queryKey: notificationKey });
  }, [query.data, client, go]);
  return query;
}

function useNow(enabled: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [enabled]);
  return now;
}

const icons = {
  queued: Clock3,
  running: LoaderCircle,
  done: CircleCheck,
  failed: OctagonAlert,
};

function Row({ job, now, open }: { job: JobItem; now: number; open: (href: string) => void }) {
  const Icon = icons[job.status];
  return (
    <li className="job-row" data-status={job.status}>
      <Icon size={18} aria-hidden="true" className="job-icon" />
      <div className="job-text">
        {/* In progress: what is being done; finished: what came out of it. */}
        <strong title={job.label}>{job.status === "done" ? job.result_title : job.label}</strong>
        <small className="job-state">
          {job.status === "failed" ? (
            <AttentionMark level="critical">{t.failed}</AttentionMark>
          ) : (
            stateText(job, now)
          )}
          {job.note && <span className="job-note"> · {job.note}</span>}
        </small>
        {job.status === "failed" && job.error && <small className="job-error">{job.error}</small>}
      </div>
      {job.href && (
        <Button size="compact" onClick={() => open(job.href!)}>
          {t.open}
        </Button>
      )}
    </li>
  );
}

export function JobQueuePanel({
  query,
  open,
  go,
  close,
}: {
  query: ReturnType<typeof useJobs>;
  open: boolean;
  go: (path: string) => void;
  close: () => void;
}) {
  const items = query.data?.items ?? [];
  const active = items.filter(isActive),
    recent = items.filter((job) => !isActive(job));
  const now = useNow(open && active.length > 0);
  const show = (href: string) => {
    close();
    go(href);
  };
  if (query.isPending) return <Skeleton rows={3} />;
  if (query.error)
    return (
      <EmptyState
        title={t.error}
        reason={query.error.message}
        action={<Button onClick={() => void query.refetch()}>{t.retry}</Button>}
      />
    );
  if (!items.length) return <p className="muted job-empty">{t.empty}</p>;
  return (
    <div className="job-queue" aria-live="polite">
      {[
        { title: t.active, rows: active },
        { title: t.recent, rows: recent },
      ]
        .filter((group) => group.rows.length)
        .map((group) => (
          <section key={group.title} className="job-group">
            <h3>
              {group.title} · {group.rows.length}
            </h3>
            <ul className="job-list">
              {group.rows.map((job) => (
                <Row key={`${job.source}:${job.id}`} job={job} now={now} open={show} />
              ))}
            </ul>
          </section>
        ))}
    </div>
  );
}
