import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { tableKey, type Detail, type View } from "./model";
import { response } from "./shared";
import { t } from "./copy";
import { layoutOf, viewDraft, type Draft, type Layout } from "./adaptive";

export function useView(table: Detail, userId: string, writable: boolean) {
  const client = useQueryClient();
  const storageKey = `p26-view:${userId}:${table.id}`;
  const initial = useRef(
    table.views.find((v) => {
      try {
        return v.id === localStorage.getItem(storageKey);
      } catch {
        return false;
      }
    }) ?? table.views[0],
  );
  const server = useRef<View | undefined>(initial.current);
  const [viewId, setViewId] = useState(initial.current?.id ?? "");
  const [draft, setDraft] = useState<Draft>(() =>
    viewDraft(initial.current, table.name),
  );
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState<"saved" | "saving" | "error">("saved");
  const latest = useRef(draft);
  const dirty = useRef(false);
  const chain = useRef(Promise.resolve());
  const epoch = useRef(0);
  const persist = useCallback(
    (body: Draft, currentEpoch: number) => {
      if (!writable) return;
      chain.current = chain.current
        .catch(() => {})
        .then(async () => {
          if (epoch.current !== currentEpoch) return;
          setState("saving");
          try {
            const current = server.current;
            const value = await response(
              current
                ? api.PATCH("/v3/tables/{identity}/views/{view_id}", {
                    params: {
                      path: { identity: table.id, view_id: current.id },
                    },
                    body: { ...body, version: current.version },
                  })
                : api.POST("/v3/tables/{identity}/views", {
                    params: { path: { identity: table.id } },
                    body,
                  }),
            );
            if (epoch.current !== currentEpoch) return;
            server.current = value;
            setViewId(value.id);
            try {
              localStorage.setItem(storageKey, value.id);
            } catch {
              /* storage is optional */
            }
            client.setQueryData<Detail>(
              [...tableKey, table.id, "detail"],
              (old) =>
                old
                  ? {
                      ...old,
                      views: [
                        ...old.views.filter((v) => v.id !== value.id),
                        value,
                      ],
                    }
                  : old,
            );
            if (latest.current === body) dirty.current = false;
            setState("saved");
          } catch (error) {
            setState("error");
            toast.error(error instanceof Error ? error.message : t.failed);
            void client.invalidateQueries({
              queryKey: [...tableKey, table.id, "detail"],
            });
          }
        });
    },
    [client, storageKey, table.id, writable],
  );
  useEffect(() => {
    if (!revision) return;
    const currentEpoch = epoch.current;
    const timer = setTimeout(() => persist(latest.current, currentEpoch), 450);
    return () => clearTimeout(timer);
  }, [revision, persist]);
  useEffect(
    () => () => {
      if (dirty.current) persist(latest.current, epoch.current);
    },
    [persist],
  );
  function update(patch: Partial<Draft>) {
    dirty.current = true;
    const next = { ...latest.current, ...patch };
    latest.current = next;
    setDraft(next);
    setRevision((r) => r + 1);
  }
  function choose(identity: string) {
    epoch.current += 1;
    dirty.current = false;
    server.current = table.views.find((v) => v.id === identity);
    const next = viewDraft(server.current, table.name);
    latest.current = next;
    setDraft(next);
    setViewId(identity);
    setRevision(0);
    setState("saved");
    try {
      localStorage.setItem(storageKey, identity);
    } catch {
      /* storage is optional */
    }
  }
  return {
    draft,
    viewId,
    state,
    update,
    choose,
    layout: layoutOf(draft.layout),
    updateLayout: (patch: Partial<Layout>) =>
      update({ layout: { ...layoutOf(latest.current.layout), ...patch } }),
    save: () => persist(latest.current, epoch.current),
  };
}
