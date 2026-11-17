import { acceptAccent, displayAccent } from "../ui/safe-accents";
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { result, sessionKey, type Me, type Prefs } from "./model";
export type PrefsPatch = Partial<Prefs> | ((prefs: Prefs) => Partial<Prefs>);

type PrefQueue = {
  chain: Promise<void>;
  revision: number;
  pending: number;
  listeners: Set<() => void>;
};
const queues = new WeakMap<QueryClient, PrefQueue>();
function preferenceQueue(client: QueryClient) {
  let queue = queues.get(client);
  if (!queue) {
    queue = {
      chain: Promise.resolve(),
      revision: 0,
      pending: 0,
      listeners: new Set(),
    };
    queues.set(client, queue);
  }
  return queue;
}

export function useAppearance(prefs: Prefs) {
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      Object.assign(document.documentElement.dataset, {
        theme:
          prefs.theme === "system"
            ? media.matches
              ? "dark"
              : "light"
            : prefs.theme,
        accent: displayAccent(prefs.accent),
        density: prefs.density,
        direction: "b",
      });
      for (const meta of document.querySelectorAll('meta[name="theme-color"]'))
        meta.setAttribute(
          "content",
          getComputedStyle(document.body).backgroundColor,
        );
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [prefs.theme, prefs.accent, prefs.density, prefs.direction]);
}

export function usePrefs(me: Me) {
  const client = useQueryClient();
  const queue = preferenceQueue(client);
  const saving = useSyncExternalStore(
    (listener) => {
      queue.listeners.add(listener);
      return () => queue.listeners.delete(listener);
    },
    () => queue.pending > 0,
  );
  const update = useCallback(
    (change: PrefsPatch) => {
      const current = client.getQueryData<Me>(sessionKey) || me;
      const patch =
        typeof change === "function" ? change(current.prefs) : change;
      if (patch.accent) acceptAccent(patch.accent, me.id);
      const prefs = {
        ...current.prefs,
        ...patch,
        direction: "b" as const,
        appearance_v6: true,
      };
      client.setQueryData(sessionKey, { ...current, prefs });
      const revision = ++queue.revision;
      queue.pending += 1;
      queue.listeners.forEach((listener) => listener());
      queue.chain = queue.chain.then(async () => {
        try {
          if (client.getQueryData<Me>(sessionKey)?.id !== me.id) return;
          await result(
            api.PUT("/v3/me/prefs", {
              body: client.getQueryData<Me>(sessionKey)?.prefs ?? prefs,
            }),
          );
        } catch {
          if (client.getQueryData<Me>(sessionKey)?.id !== me.id) return;
          toast.error(s.prefsFailed);
          if (queue.revision === revision)
            await client.invalidateQueries({ queryKey: sessionKey });
        } finally {
          queue.pending -= 1;
          queue.listeners.forEach((listener) => listener());
        }
      });
    },
    [client, me, queue],
  );
  useEffect(() => {
    const current = client.getQueryData<Me>(sessionKey);
    if (current && current.prefs.appearance_v6 !== true)
      update({ accent: current.prefs.accent, appearance_v6: true });
  }, [client, update]);
  useAppearance(me.prefs);
  return { update, saving };
}
