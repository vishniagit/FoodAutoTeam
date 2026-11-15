import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { result, sessionKey, type Me, type Prefs } from "./model";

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
        accent: prefs.accent,
        density: prefs.density,
        direction: prefs.direction,
      });
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [prefs.theme, prefs.accent, prefs.density, prefs.direction]);
}

export function usePrefs(me: Me) {
  const client = useQueryClient();
  const chain = useRef(Promise.resolve());
  const count = useRef(0);
  const active = useRef(true);
  const abort = useRef<AbortController | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      abort.current?.abort();
    };
  }, []);
  function update(patch: Partial<Prefs>) {
    const current = client.getQueryData<Me>(sessionKey) || me;
    const prefs = { ...current.prefs, ...patch };
    client.setQueryData(sessionKey, { ...current, prefs });
    const revision = ++count.current;
    setSaving(true);
    chain.current = chain.current.then(async () => {
      if (!active.current || client.getQueryData<Me>(sessionKey)?.id !== me.id)
        return;
      abort.current = new AbortController();
      try {
        await result(
          api.PUT("/v3/me/prefs", {
            body: prefs,
            signal: abort.current.signal,
          }),
        );
      } catch {
        if (!active.current) return;
        toast.error(s.prefsFailed);
        if (count.current === revision)
          await client.invalidateQueries({ queryKey: sessionKey });
      } finally {
        if (active.current && count.current === revision) setSaving(false);
      }
    });
  }
  useAppearance(me.prefs);
  return { update, saving };
}
