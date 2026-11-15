import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { getMe, sessionKey, result, type Me } from "../shell/model";
import type { ChartSettings } from "./chart-model";

export function useChartSettings(
  id: string,
  initial: ChartSettings,
  fixed = false,
) {
  const lab = window.location.pathname.startsWith("/lab");
  const client = useQueryClient();
  const me = useQuery({
    queryKey: sessionKey,
    queryFn: getMe,
    enabled: !lab,
    staleTime: 60_000,
  });
  const key = ["chart-preferences", me.data?.tenant_id, me.data?.id, id];
  const query = useQuery({
    queryKey: key,
    queryFn: () =>
      result(
        api.GET("/v3/charts/preferences/{chart_id}", {
          params: { path: { chart_id: id } },
        }),
      ),
    enabled: !lab && !!me.data && !fixed,
    staleTime: Infinity,
  });
  const scope = `${me.data?.tenant_id}:${me.data?.id}:${id}`;
  const [draft, setDraft] = useState<{
    scope: string;
    value: ChartSettings;
  } | null>(() => {
    if (!lab) return null;
    try {
      const saved = JSON.parse(
        localStorage.getItem("slimteam.lab.chart." + id) ?? "null",
      );
      return saved ? { scope, value: { ...initial, ...saved } } : null;
    } catch {
      return null;
    }
  });
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">(
    "idle",
  );
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const revision = useRef(0);
  const pending = useRef<{ scope: string; value: ChartSettings } | null>(null);
  const stored = fixed
    ? (draft?.value ?? initial)
    : draft?.scope === scope
      ? draft.value
      : (query.data ?? initial);
  const current = useMemo<ChartSettings>(
    () => ({ ...initial, ...stored, hidden: stored.hidden ?? initial.hidden }),
    [initial, stored],
  );
  function save(value: ChartSettings) {
    pending.current = { scope, value };
    setDraft({ scope, value });
    if (lab || fixed) {
      if (lab)
        localStorage.setItem("slimteam.lab.chart." + id, JSON.stringify(value));
      setStatus("saved");
      return;
    }
    const version = ++revision.current;
    setStatus("saving");
    queue.current = queue.current
      .catch(() => {})
      .then(async () => {
        try {
          const saved = await result(
            api.PUT("/v3/charts/preferences/{chart_id}", {
              params: { path: { chart_id: id } },
              body: value,
            }),
          );
          client.setQueryData(key, saved);
          client.setQueryData<Me>(sessionKey, (old) =>
            old
              ? {
                  ...old,
                  prefs: {
                    ...old.prefs,
                    charts: {
                      ...((old.prefs.charts as Record<string, unknown>) ?? {}),
                      [id]: saved,
                    },
                  },
                }
              : old,
          );
          if (revision.current === version) setStatus("saved");
        } catch {
          if (revision.current === version) setStatus("error");
        }
      });
  }
  return {
    owner: me.data ? `${me.data.tenant_id}:${me.data.id}` : "lab",
    canReport: lab || !!me.data?.permissions.includes("reports.read"),
    settings: current as ChartSettings,
    update: (patch: Partial<ChartSettings>) =>
      save({
        ...(pending.current?.scope === scope ? pending.current.value : current),
        ...patch,
      }),
    reset: () => save(initial),
    retry: () => save(current as ChartSettings),
    status,
    loading: !lab && !fixed && query.isPending && !!me.data,
  };
}
