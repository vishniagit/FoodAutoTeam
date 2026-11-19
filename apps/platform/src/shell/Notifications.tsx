import { Fragment } from "react";
import { v6 } from "../i18n/v6";
import Approvals from "../sections/tasks/Approvals";
import { useEffect, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Bell, CheckCheck, CheckSquare, CircleCheck, Info } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import { mobileCopy as t } from "../i18n/mobile";
import {
  Button,
  IconButton,
  Select,
  EmptyState,
  Skeleton,
  Badge,
} from "../ui/primitives";
import { Tabs } from "../ui/overlays";
import { SidePanel } from "../ui/SidePanel";
import { result } from "./model";
import {
  browserEnabled,
  browserSettingKey,
  notificationKey,
  notificationPath,
  unreadLabel,
  type Notice,
} from "./notification-model";

export default function Notifications({
  subject,
  connection,
  open,
  setOpen,
  go,
  quiet,
}: {
  subject: string;
  connection: string;
  open: boolean;
  setOpen: (v: boolean) => void;
  go: (path: string) => void;
  quiet: boolean;
}) {
  const client = useQueryClient();
  const [state, setState] = useState<"unread" | "all">("unread");
  const [category, setCategory] = useState<
    "all" | "tasks" | "approvals" | "events"
  >("all");
  const [cards, setCards] = useState<Notice[]>([]);
  const summary = useQuery({
    queryKey: [...notificationKey, "summary"],
    queryFn: ({ signal }) =>
      result(api.GET("/notifications/inbox/summary", { signal })),
    refetchInterval: connection === "connected" ? false : 60_000,
  });
  const inbox = useInfiniteQuery({
    queryKey: [...notificationKey, "inbox", state, category],
    enabled: open,
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/notifications/inbox", {
          signal,
          params: { query: { state, category, limit: 25, cursor: pageParam } },
        }),
      ),
    getNextPageParam: (page) =>
      page.has_more ? (page.next_cursor ?? undefined) : undefined,
    refetchInterval: connection === "connected" ? false : 60_000,
  });
  const read = useMutation({
    mutationFn: async (items: Notice[] | "all") => {
      const seen: { id: string; seen_event_count: number }[] = [];
      if (items === "all") {
        // Freeze exact event counts before writing receipts, including unloaded pages.
        let cursor: string | undefined;
        do {
          const page = await result(
            api.GET("/notifications/inbox", {
              params: { query: { state: "unread", limit: 100, cursor } },
            }),
          );
          seen.push(
            ...page.items.map((item) => ({
              id: item.id,
              seen_event_count: item.event_count,
            })),
          );
          cursor = page.has_more ? (page.next_cursor ?? undefined) : undefined;
        } while (cursor);
      } else
        seen.push(
          ...items.map((item) => ({
            id: item.id,
            seen_event_count: item.event_count,
          })),
        );
      for (let at = 0; at < seen.length; at += 100)
        await result(
          api.POST("/notifications/inbox/read", {
            body: { items: seen.slice(at, at + 100) },
          }),
        );
    },
    onSuccess: (_, items) => {
      setCards((old) =>
        items === "all"
          ? []
          : old.filter((card) => !items.some((i) => i.id === card.id)),
      );
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: notificationKey });
    },
    onError: () => toast.error(t.readError),
  });
  function openNotice(item: Notice) {
    const path = notificationPath(item.href);
    if (!path) return;
    if (item.unread) read.mutate([item]);
    setCards((old) => old.filter((c) => c.id !== item.id));
    setOpen(false);
    go(path);
  }
  useEffect(() => {
    const controller = new AbortController();
    const started = Date.now() - 1000;
    let pending = new Set<string>();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const receive = (event: Event) => {
      const payload = (event as CustomEvent<{ id?: string }>).detail;
      if (!payload.id) return;
      pending.add(payload.id);
      clearTimeout(timer);
      timer = setTimeout(() => {
        const ids = pending;
        pending = new Set();
        void result(
          api.GET("/notifications/inbox", {
            signal: controller.signal,
            params: { query: { limit: 100 } },
          }),
        )
          .then((page) => {
            if (controller.signal.aborted) return;
            const fresh = page.items.filter(
              (item) =>
                ids.has(item.id) &&
                !item.kind.startsWith("committee.") &&
                item.unread &&
                Date.parse(item.last_event_at) >= started,
            );
            setCards((old) =>
              [
                ...fresh,
                ...old.filter((o) => !fresh.some((f) => f.id === o.id)),
              ].slice(0, 3),
            );
            if (
              browserEnabled(subject) &&
              "Notification" in window &&
              Notification.permission === "granted"
            ) {
              void navigator.serviceWorker
                ?.getRegistration()
                .then((registration) => {
                  for (const item of fresh)
                    void registration
                      ?.showNotification(item.title, {
                        body: item.description || undefined,
                        tag: item.id,
                        icon: "/icon-192.png",
                        data: { path: notificationPath(item.href) || "/home" },
                      })
                      .catch(() => undefined);
                })
                .catch(() => undefined);
            }
          })
          .catch(() => undefined);
      }, 100);
    };
    window.addEventListener("platform:notification", receive);
    return () => {
      controller.abort();
      clearTimeout(timer);
      window.removeEventListener("platform:notification", receive);
    };
  }, [subject]);
  const count = summary.data?.unread_count;
  const rows = [
    ...new Map(
      inbox.data?.pages
        .flatMap((page) => page.items)
        .map((item) => [item.id, item]),
    ).values(),
  ];
  return (
    <>
      <IconButton
        className="notification-trigger"
        label={`${t.notifications}${count !== undefined ? `: ${unreadLabel(count)}` : ""}`}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        <Bell size={18} />
        {count !== undefined && count > 0 && (
          <span className="notice-count">{unreadLabel(count)}</span>
        )}
      </IconButton>
      <SidePanel
        open={open}
        close={() => setOpen(false)}
        title={t.notifications}
        description={t.emptyReason}
        className="notification-panel"
        icon={<Bell size={20} />}
        tabs={
          <Tabs
            value={state}
            onChange={(value) => setState(value as typeof state)}
            label={t.notifications}
            items={[
              {
                value: "unread",
                label: `${v6.unread} · ${count !== undefined ? unreadLabel(count) : "—"}`,
              },
              { value: "all", label: v6.all },
            ]}
          />
        }
        footer={
          <Button
            variant="primary"
            disabled={!count || read.isPending}
            onClick={() => read.mutate("all")}
          >
            <CheckCheck size={16} />
            {t.readAll}
          </Button>
        }
      >
        {open && <Approvals />}
        <div className="notice-toolbar">
          <Button
            onClick={() => {
              setOpen(false);
              go("/settings/notifications");
            }}
          >
            {t.configure}
          </Button>
        </div>
        <Select
          label={t.all}
          value={category}
          onChange={(value) => setCategory(value as typeof category)}
          options={Object.entries(t.categories).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <div
          className="panel-scroll"
          tabIndex={0}
          role="region"
          aria-label={t.notifications}
        >
          {inbox.isPending && <Skeleton rows={4} />}
          {inbox.isError && (
            <div role="alert">
              <p>{t.error}</p>
              <Button onClick={() => void inbox.refetch()}>{t.retry}</Button>
            </div>
          )}
          {!inbox.isPending && !inbox.isError && !rows.length && (
            <EmptyState
              title={state === "unread" ? t.empty : t.emptyHistory}
              reason={t.emptyReason}
            />
          )}
          <ul className="notice-list">
            {rows.map((item, index) => {
              const day = (date: string) =>
                new Intl.DateTimeFormat("sv-SE", {
                  timeZone: "Europe/Moscow",
                }).format(new Date(date));
              const group =
                day(item.last_event_at) === day(new Date().toISOString())
                  ? v6.today
                  : v6.earlier;
              const previousGroup =
                index > 0 &&
                (day(rows[index - 1].last_event_at) ===
                day(new Date().toISOString())
                  ? v6.today
                  : v6.earlier);
              const Icon = item.resolved_at
                ? CircleCheck
                : item.category === "tasks"
                  ? CheckSquare
                  : Info;
              return (
                <Fragment key={item.id}>
                  {group !== previousGroup && (
                    <li className="notice-group">
                      <h3>{group}</h3>
                    </li>
                  )}
                  <li className={`notice-item ${item.unread ? "unread" : ""}`}>
                    <Icon size={20} aria-hidden="true" />
                    <div>
                      <strong>{item.title}</strong>
                      {item.object_label && <p>{item.object_label}</p>}
                      {item.description && (
                        <p className="muted small">{item.description}</p>
                      )}
                      <p className="muted small">
                        <time dateTime={item.last_event_at}>
                          {new Date(item.last_event_at).toLocaleString("ru-RU")}
                        </time>{" "}
                        · {t.events}: {item.event_count}
                      </p>
                      {item.resolved_at ? (
                        <Badge tone="success">{t.resolved}</Badge>
                      ) : (
                        item.status_label && <Badge>{item.status_label}</Badge>
                      )}
                      <div className="notice-toolbar">
                        {notificationPath(item.href) && (
                          <Button onClick={() => openNotice(item)}>
                            {t.open}
                          </Button>
                        )}
                        {item.unread ? (
                          <Button
                            disabled={read.isPending}
                            onClick={() => read.mutate([item])}
                          >
                            {t.read}
                          </Button>
                        ) : item.read_at ? (
                          <span className="muted small">{t.read}</span>
                        ) : null}
                      </div>
                    </div>
                  </li>
                </Fragment>
              );
            })}
          </ul>
          {inbox.hasNextPage && (
            <Button
              disabled={inbox.isFetchingNextPage}
              onClick={() => void inbox.fetchNextPage()}
            >
              {t.older}
            </Button>
          )}
        </div>
        <BrowserNotifications subject={subject} />
      </SidePanel>
      <div
        className={`notice-cards ${quiet || open ? "quiet" : ""}`}
        aria-live="polite"
        aria-relevant="additions"
      >
        {cards.map((item) => (
          <article key={`${item.id}:${item.event_count}`}>
            <strong>{item.title}</strong>
            <div className="notice-toolbar">
              {notificationPath(item.href) && (
                <Button onClick={() => openNotice(item)}>{t.open}</Button>
              )}
              <Button
                onClick={() =>
                  setCards((old) => old.filter((o) => o.id !== item.id))
                }
              >
                {t.hide}
              </Button>
            </div>
          </article>
        ))}
      </div>
    </>
  );
}

export function BrowserNotifications({ subject }: { subject: string }) {
  const supported =
    "Notification" in window &&
    "serviceWorker" in navigator &&
    window.isSecureContext;
  const [permission, setPermission] = useState(
    supported ? Notification.permission : "unsupported",
  );
  const [enabled, setEnabled] = useState(() => browserEnabled(subject));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const sync = () => {
      if (supported) setPermission(Notification.permission);
    };
    window.addEventListener("focus", sync);
    return () => window.removeEventListener("focus", sync);
  }, [supported]);
  async function toggle() {
    setBusy(true);
    try {
      if (enabled) {
        localStorage.removeItem(browserSettingKey(subject));
        setEnabled(false);
        return;
      }
      const next = await Notification.requestPermission();
      setPermission(next);
      if (next === "granted") {
        const registration = await navigator.serviceWorker.getRegistration();
        if (!registration?.active) throw new Error("worker unavailable");
        localStorage.setItem(browserSettingKey(subject), "on");
        setEnabled(true);
      }
    } catch {
      toast.error(t.browserError);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="browser-notifications">
      <p className="small muted" role="status">
        {permission === "unsupported"
          ? t.browserUnsupported
          : permission === "denied"
            ? t.browserDenied
            : enabled && permission === "granted"
              ? t.browserEnabled
              : t.browserDisabled}
      </p>
      {supported && permission !== "denied" && (
        <Button disabled={busy} onClick={() => void toggle()}>
          {enabled ? t.browserOn : t.browserOff}
        </Button>
      )}
    </div>
  );
}
