import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { shell as s } from "../i18n/shell";
import { actionNotice, eventKeys, retryDelay } from "./model";

export function tableNotice(payload: Record<string, unknown>, subject: string, pathname: string) {
  const match = /^\/tables\/([^/]+)$/.exec(pathname);
  return !!match && decodeURIComponent(match[1]) === payload.table_id && typeof payload.actor === "string" && payload.actor !== subject;
}
export function useLiveEvents(subject: string, pathname = location.pathname) {
  const currentPath = useRef(pathname);
  currentPath.current = pathname;
  const client = useQueryClient();
  const [connection, setConnection] = useState<
    "connected" | "connecting" | "offline"
  >("connecting");
  useEffect(() => {
    let source: EventSource | undefined,
      timer: ReturnType<typeof setTimeout> | undefined,
      snapshotTimer: ReturnType<typeof setTimeout> | undefined,
      tableTimer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false,
      attempt = 0,
      connectedOnce = false;
    const seen = new Set<string>();
    let foreignTables = new Set<string>();
    const snapshotQueries = new Set<string>();
    function connect() {
      if (stopped || document.hidden) return;
      if (!navigator.onLine) {
        setConnection("offline");
        return;
      }
      setConnection("connecting");
      source = new EventSource("/api/v3/events", { withCredentials: true });
      source.addEventListener("ready", () => {
        attempt = 0;
        setConnection("connected");
        if (connectedOnce) void client.refetchQueries({ type: "active", stale: true,
          predicate: query => Date.now() - Math.max(query.state.dataUpdatedAt, query.state.errorUpdatedAt) >= 60_000,
        }, { cancelRefetch: false });
        connectedOnce = true;
      });
      source.addEventListener("auth_required", () => {
        source?.close();
        window.dispatchEvent(
          new CustomEvent("platform:auth-check", { detail: 401 }),
        );
      });
      for (const kind of Object.keys(eventKeys) as (keyof typeof eventKeys)[]) {
        source.addEventListener(kind, (event: MessageEvent<string>) => {
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(event.data) as Record<string, unknown>;
          } catch {
            return;
          }
          const key = `${kind}:${event.data}`;
          if (seen.has(key)) return;
          seen.add(key);
          if (seen.size > 500) seen.delete(seen.values().next().value!);
          if (kind === "notification") {
            window.dispatchEvent(new CustomEvent("platform:notification", { detail: payload }));
            if (typeof payload.kind === "string" && payload.kind.startsWith("committee.")) {
              void client.invalidateQueries({ queryKey: ["platform", "myday"] }, { cancelRefetch: false });
              void client.invalidateQueries({ queryKey: ["platform", "committee"] }, { cancelRefetch: false });
            }
          }
          if (kind === "snapshot_updated") {
            const affected: Record<string, string[]> = {
              myday: ["myday"], insights: ["insights"],
              pnl_month: ["finance"], expense_structure: ["finance"], product_economics: ["products", "finance"],
              sales_focus: ["sales"], sales_signals: ["sales"], sales_prices: ["sales"],
            };
            for (const key of affected[String(payload.kind)] ?? []) snapshotQueries.add(key);
            clearTimeout(snapshotTimer);
            snapshotTimer = setTimeout(() => {
              for (const query of snapshotQueries)
                void client.invalidateQueries({ queryKey: ["platform", query],
                  predicate: entry => entry.queryKey[2] !== "catalog",
                }, { cancelRefetch: false });
              snapshotQueries.clear();
            }, 100);
            return;
          }
          if (kind === "table_changed") {
            // Imports and bulk edits emit several audit records in one SSE poll.
            // Coalesce them before refetching every cursor page of a large grid.
            if (typeof payload.table_id === "string" && typeof payload.actor === "string" && payload.actor !== subject) foreignTables.add(payload.table_id);
            clearTimeout(tableTimer);
            tableTimer = setTimeout(() => {
              for (const query of eventKeys.table_changed)
                void client.invalidateQueries(
                  { queryKey: ["platform", query] },
                  { cancelRefetch: false },
                );
              if ([...foreignTables].some(table_id => tableNotice({table_id, actor: "another-user"}, subject, currentPath.current))) toast(s.tableChanged);
              foreignTables = new Set();
            }, 100);
            return;
          }
          for (const query of eventKeys[kind])
            void client.invalidateQueries({ queryKey: ["platform", query] }, { cancelRefetch: false });
          const notice = actionNotice(kind, payload);
          const text = notice
            ? s[notice]
            : {
                ai_job: s.aiUpdated,
                mp_action: s.actionUpdated,
                notification: s.newNotification,
                sync_completed: s.syncCompleted,
                table_changed: s.tableChanged,
                snapshot_updated: "",
                task_changed: "",
                chat_changed: "",
                discussion_changed: "",
              }[kind];
          if (text && kind !== "notification") toast(text);

        });
      }
      source.onerror = () => {
        source?.close();
        setConnection("offline");
        timer = setTimeout(connect, retryDelay(attempt++));
      };
    }
    const online = () => {
      clearTimeout(timer);
      source?.close();
      connect();
    };
    const offline = () => {
      clearTimeout(timer);
      source?.close();
      setConnection("offline");
    };
    const visibility = () => document.hidden ? offline() : online();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearTimeout(tableTimer);
      clearTimeout(snapshotTimer);
      source?.close();
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [client, subject]);
  return connection;
}
