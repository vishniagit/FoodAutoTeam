import { useContext, useState, useSyncExternalStore } from "react";
import { QueryClientContext, type QueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { result, sessionKey, type Me } from "../shell/model";
import { tableDefaults, type TableSettings } from "./table-settings";
import { tableCopy } from "./table-copy";

type Queue = {
  timer?: ReturnType<typeof setTimeout>;
  chain: Promise<void>;
  status: "idle" | "saving" | "saved" | "error";
  listeners: Set<() => void>;
};
const queues = new WeakMap<QueryClient, Map<string, Queue>>();
function getQueue(client: QueryClient, owner: string) {
  let users = queues.get(client);
  if (!users) {
    users = new Map();
    queues.set(client, users);
  }
  let queue = users.get(owner);
  if (!queue) {
    queue = { chain: Promise.resolve(), status: "idle", listeners: new Set() };
    users.set(owner, queue);
  }
  return queue;
}
function status(queue: Queue, value: Queue["status"]) {
  queue.status = value;
  queue.listeners.forEach((fn) => fn());
}
function persist(client: QueryClient, owner: string, queue: Queue) {
  queue.chain = queue.chain.then(async () => {
    const current = client.getQueryData<Me>(sessionKey);
    if (!current || `${current.tenant_id}:${current.id}` !== owner) return;
    try {
      await result(api.PUT("/v3/me/prefs", { body: current.prefs }));
      if (client.getQueryData<Me>(sessionKey)?.prefs === current.prefs)
        status(queue, "saved");
    } catch {
      status(queue, "error");
    }
  });
  return queue.chain;
}
function schedule(client: QueryClient, owner: string) {
  const queue = getQueue(client, owner);
  clearTimeout(queue.timer);
  status(queue, "saving");
  queue.timer = setTimeout(() => {
    void persist(client, owner, queue);
  }, 800);
}
/** Export must observe the view just chosen, including edits inside the debounce interval. */
export async function flushTablePreferences(client?: QueryClient) {
  const me = client?.getQueryData<Me>(sessionKey);
  if (!client || !me) return;
  const owner = `${me.tenant_id}:${me.id}`,
    queue = getQueue(client, owner);
  if (queue.status === "idle" || queue.status === "saved") return;
  clearTimeout(queue.timer);
  await persist(client, owner, queue);
  if (queue.status === "error") throw new Error(tableCopy.failed);
}

/** Uses the existing session cache. Detached lab previews remain local to their instance. */
export function useTablePreferences(id: string) {
  const client = useContext(QueryClientContext);
  const me = useSyncExternalStore(
    (fn) =>
      client
        ? client.getQueryCache().subscribe((event) => {
            if (
              event.type === "updated" &&
              event.query.queryKey[0] === sessionKey[0]
            )
              fn();
          })
        : () => {},
    () => client?.getQueryData<Me>(sessionKey),
  );
  const owner = me ? `${me.tenant_id}:${me.id}` : "preview";
  const queue = client && me ? getQueue(client, owner) : undefined;
  const saving = useSyncExternalStore(
    (fn) => {
      queue?.listeners.add(fn);
      return () => {
        queue?.listeners.delete(fn);
      };
    },
    () => queue?.status ?? "idle",
  );
  const [preview, setPreview] = useState<Record<string, TableSettings>>({});
  function save(value: TableSettings) {
    if (!client || !me || location.pathname.startsWith("/lab")) {
      setPreview((old) => ({ ...old, [id]: value }));
      return;
    }
    const latest = client.getQueryData<Me>(sessionKey);
    if (!latest || `${latest.tenant_id}:${latest.id}` !== owner) return;
    client.setQueryData<Me>(sessionKey, {
      ...latest,
      prefs: {
        ...latest.prefs,
        tables: { ...latest.prefs.tables, [id]: value },
      },
    });
    schedule(client, owner);
  }
  return {
    stored:
      me && !location.pathname.startsWith("/lab")
        ? (me.prefs.tables?.[id] as TableSettings | undefined)
        : preview[id],
    globalDensity:
      me?.prefs.density ??
      document.documentElement.dataset.density ??
      "comfort",
    save,
    reset: () => save(tableDefaults()),
    status: saving,
    retry: () => {
      if (client && me) schedule(client, owner);
    },
  };
}

export type RegistryTableState = {
  supplyFilters?: { threshold?: number; ending?: boolean; sort?: string };
  /** U22: a page explainer the user collapsed (e.g. tables.intro). */
  introHidden?: boolean;
  /** T24: the three-step coach mark of template tables was finished or skipped (tables.coach). */
  coachDone?: boolean;
  sorting?: { id: string; desc: boolean }[];
  search?: string;
  groupBy?: string;
  customFilters?: import("./custom-field-model").CustomFilter[];
};
export function useRegistryTableState(id: string) {
  const client = useContext(QueryClientContext);
  const me = useSyncExternalStore(
    (fn) =>
      client
        ? client.getQueryCache().subscribe((event) => {
            if (
              event.type === "updated" &&
              event.query.queryKey[0] === sessionKey[0]
            )
              fn();
          })
        : () => {},
    () => client?.getQueryData<Me>(sessionKey),
  );
  const [preview, setPreview] = useState<RegistryTableState>({});
  const states = (me?.prefs.registry_tables ?? {}) as Record<
    string,
    RegistryTableState
  >;
  return {
    state: states[id] ?? preview,
    save: (patch: RegistryTableState) => {
      if (!client || !me) {
        setPreview((old) => ({ ...old, ...patch }));
        return;
      }
      const latest = client.getQueryData<Me>(sessionKey);
      if (!latest) return;
      const all = (latest.prefs.registry_tables ?? {}) as Record<
        string,
        RegistryTableState
      >;
      client.setQueryData<Me>(sessionKey, {
        ...latest,
        prefs: {
          ...latest.prefs,
          registry_tables: { ...all, [id]: { ...all[id], ...patch } },
        },
      } as Me);
      schedule(client, `${me.tenant_id}:${me.id}`);
    },
  };
}

export function updateRegistryPreferences(
  client: QueryClient,
  patch: Partial<Me["prefs"]>,
) {
  const current = client.getQueryData<Me>(sessionKey);
  if (!current) return;
  client.setQueryData<Me>(sessionKey, {
    ...current,
    prefs: { ...current.prefs, ...patch },
  });
  schedule(client, `${current.tenant_id}:${current.id}`);
}
