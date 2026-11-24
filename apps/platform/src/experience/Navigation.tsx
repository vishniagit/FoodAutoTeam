import { useScreenAddress } from "./address";
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useRouter, useRouterState } from "@tanstack/react-router";
import { ExternalLink, PanelRightOpen } from "lucide-react";
import { addTab, type SearchItem } from "../shell/model";
import { Button, IconButton } from "../ui/primitives";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "./context";
import { internalPath } from "./model";
import { useBlockProjection } from "./block-context";
type Crumb = { path: string; title: string };
const EMPTY_TRAIL: Crumb[] = [];
export function useDrillDown() {
  const context = useExperience(),
    router = useRouter({ warn: false });
  const trail =
    (router?.history.location.state as { p23Trail?: Crumb[] } | undefined)
      ?.p23Trail ?? EMPTY_TRAIL;
  const remember = () => {
    const source = router.history.location.href;
    const heading =
      document.querySelector(".p23-route:not([hidden]) h1")?.textContent ||
      document.title;
    return [...trail, { path: source, title: heading }].slice(-8);
  };
  return (href: string, object?: SearchItem) => {
    const path = internalPath(href);
    if (
      object &&
      ["product", "task", "table", "report", "knowledge"].includes(object.kind)
    )
      context?.update({
        open_tabs: addTab(
          context.me.prefs.open_tabs,
          object as Parameters<typeof addTab>[1],
        ),
        object_paths: Object.fromEntries(
          [
            ...Object.entries(context.me.prefs.object_paths ?? {}).filter(
              ([key]) => key !== `${object.kind}:${object.id}`,
            ),
            [`${object.kind}:${object.id}`, path],
          ].slice(-20),
        ),
      });
    context?.dismiss();
    if (router) router.history.push(path, { p23Trail: remember() });
    else context?.go(path);
  };
}
export function DrillLink({
  href,
  title,
  object,
  children,
  className = "",
  compact = false,
}: {
  href: string;
  title: string;
  object?: SearchItem;
  children?: ReactNode;
  className?: string;
  compact?: boolean;
}) {
  const context = useExperience();
  const drill = useDrillDown();
  const path = internalPath(href);
  return (
    <span className={`p23-drill ${className}`}>
      <a
        href={path}
        title={title}
        // A link with its own content is named by that content (WCAG 2.5.3).
        aria-label={children ? undefined : title}
        onClick={(e) => {
          if (object && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            context?.open(object, path);
            return;
          }
          if (e.button !== 0 || e.shiftKey || e.altKey) return;
          e.preventDefault();
          drill(path, object);
        }}
        onAuxClick={(e) => {
          if (object && e.button === 1) {
            e.preventDefault();
            context?.open(object, path);
          }
        }}
      >
        {children ?? title}
      </a>
      {object && !compact && (
        <IconButton
          label={`${t.quick}: ${object.title}`}
          onClick={() => context?.inspect(object)}
        >
          <PanelRightOpen size={13} />
        </IconButton>
      )}
      {object && !compact && (
        <IconButton
          label={`${t.newTab}: ${object.title}`}
          onClick={() => context?.open(object, path)}
        >
          <ExternalLink size={13} />
        </IconButton>
      )}
    </span>
  );
}
export function Breadcrumbs() {
  const router = useRouter();
  const trail = useRouterState({
    select: (state) =>
      (state.location.state as { p23Trail?: Crumb[] }).p23Trail ?? EMPTY_TRAIL,
  });
  if (!trail.length) return null;
  return (
    <nav className="p23-breadcrumbs" aria-label={t.breadcrumbs}>
      <Button
        variant="ghost"
        onClick={() => {
          if (router.history.canGoBack()) router.history.back();
          else router.history.replace(internalPath(trail.at(-1)!.path));
        }}
      >
        {t.back}
      </Button>
      {trail.map((c, i) => (
        <a
          key={i}
          href={internalPath(c.path)}
          onClick={(e) => {
            if (e.ctrlKey || e.metaKey || e.button) return;
            e.preventDefault();
            router.history.push(internalPath(c.path), {
              p23Trail: trail.slice(0, i),
            });
          }}
        >
          {c.title}
        </a>
      ))}
    </nav>
  );
}
/** Restore the viewport and any internal scroller after lazy content settles. */
export function ScrollMemory() {
  const key = useRouterState({
    select: (state) => state.location.state.__TSR_key,
  });
  const positions = useRef(
    new Map<string, { viewport: number; main: number }>(),
  );
  useLayoutEffect(() => {
    const previous = history.scrollRestoration;
    history.scrollRestoration = "manual";
    return () => {
      history.scrollRestoration = previous;
    };
  }, []);
  useLayoutEffect(() => {
    const node = document.querySelector<HTMLElement>("main#content");
    if (!node || !key) return;
    const cache = positions.current;
    const target = cache.get(key) ?? { viewport: 0, main: 0 };
    let restored = false;
    const restore = () => {
      if (restored) return;
      window.scrollTo({ top: target.viewport, behavior: "instant" });
      node.scrollTop = target.main;
      restored =
        document.documentElement.scrollHeight >=
          target.viewport + innerHeight && node.scrollTop === target.main;
    };
    restore();
    const observer = new ResizeObserver(restore);
    const content = node.querySelector(".p23-route:not([hidden])");
    if (content) observer.observe(content);
    const cancel = () => {
      restored = true;
    };
    const remember = () => {
      if (restored)
        cache.set(key, { viewport: window.scrollY, main: node.scrollTop });
    };
    window.addEventListener("scroll", remember, { passive: true });
    node.addEventListener("scroll", remember, { passive: true });
    window.addEventListener("wheel", cancel, { passive: true });
    window.addEventListener("touchstart", cancel, { passive: true });
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", remember);
      node.removeEventListener("scroll", remember);
      window.removeEventListener("wheel", cancel);
      window.removeEventListener("touchstart", cancel);
    };
  }, [key]);
  return null;
}
export function useScreenParams() {
  const address = useScreenAddress();
  return new URL(address, "https://platform.invalid").searchParams;
}

export function useAddressTab<T extends string>(
  values: readonly T[],
  fallback: T,
  key = "tab",
) {
  const router = useRouter({ warn: false });
  const address = useScreenAddress();
  const projection = useBlockProjection();
  const [local, setLocal] = useState<T>();
  const requested = new URL(address, "https://platform.invalid").searchParams.get(key);
  const tab = !router && local && values.includes(local) ? local : values.find(value => value === requested) ?? fallback;
  const setTab = useCallback((value: T, patch: Record<string, string | null> = {}, replace = false) => {
    if (projection) return;
    if (!router) { setLocal(value); return; }
    const url = new URL(router.history.location.href, "https://platform.invalid");
    for (const [name, next] of Object.entries({ ...patch, [key]: value })) {
      if (next === null) url.searchParams.delete(name);
      else url.searchParams.set(name, next);
    }
    const next = url.pathname + url.search + url.hash;
    if (next !== router.history.location.href) {
      const state = { p23Trail: (router.history.location.state as { p23Trail?: Crumb[] }).p23Trail };
      if (replace) router.history.replace(next, state);
      else router.history.push(next, state);
    }
  }, [router, key, projection]);
  return [tab, setTab] as const;
}

export function useScreenState<T>(
  name: string,
  initial: T | ((params: URLSearchParams) => T),
  preferTabAddress = name === "tab" || name.endsWith(":tab"),
) {
  const projection = useBlockProjection();
  const context = useExperience();
  const address = useScreenAddress();
  const params = useScreenParams();
  const storage = new URL(address, "https://platform.invalid");
  if (storage.pathname === "/tasks") storage.searchParams.delete("task");
  const storageAddress = storage.pathname + storage.search + storage.hash;
  const key = `slimteam:p23:${context?.me.tenant_id ?? "lab"}:${context?.me.id ?? "lab"}:${storageAddress}:${name}`;
  const [value, set] = useState<T>(() => {
    if (projection)
      return initial instanceof Function ? initial(params) : initial;
    if (preferTabAddress && params.has("tab"))
      return initial instanceof Function ? initial(params) : initial;
    try {
      const saved = sessionStorage.getItem(key);
      if (saved !== null) return JSON.parse(saved) as T;
    } catch {
      /* Storage may be disabled. */
    }
    return initial instanceof Function ? initial(params) : initial;
  });
  const update = (next: T | ((prev: T) => T)) => {
    set((prev) => {
      const v = next instanceof Function ? next(prev) : next;
      try {
        if (!projection) sessionStorage.setItem(key, JSON.stringify(v));
      } catch {
        /* In-memory navigation still works. */
      }
      return v;
    });
  };
  return [value, update] as const;
}
