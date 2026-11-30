import type { Task } from "../sections/tasks/model";
import { v6 } from "../i18n/v6";
import { navPins, type NavPin } from "./nav-prefs";
import { safeAccents, displayAccent } from "../ui/safe-accents";
import { p23 } from "../i18n/p23";
import { p12 } from "../i18n/p12";
import { useCallback, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { copy3 } from "../i18n/iteration3";
import { Button, Select, Switch } from "../ui/primitives";
import { useJobs } from "./JobQueue";
import { useLiveEvents } from "./events";
import { usePrefs } from "./preferences";
import { result, addTab, objectPath, objectSection, type Me, type Prefs, type SearchItem } from "./model";
import { type Section, type InstallEvent } from "./WorkspaceRoutes";

export function useWorkspaceShell({
  me,
  pathname,
  go,
  onLogout,
}: {
  me: Me;
  pathname: string;
  go: (path: string) => void;
  onLogout: () => Promise<void>;
}) {
  const { update, saving } = usePrefs(me);
  const address = useRouterState({ select: (state) => state.location.href });
  const connection = useLiveEvents(me.id, location.pathname);
  const [command, setCommand] = useState(false),
    [dock, setDock] = useState(false),
    [notifications, setNotifications] = useState(false);
  const [queue, setQueue] = useState(false),
    [mobile, setMobile] = useState(false),
    [create, setCreate] = useState(false);
  useEffect(() => {
    const openBlockAssistant = () => setDock(true);
    window.addEventListener("platform:block-assistant", openBlockAssistant);
    return () => window.removeEventListener("platform:block-assistant", openBlockAssistant);
  }, []);
  const [insightTask, setInsightTask] = useState<
    { sku_id: string; title: string } | undefined
  >();
  const [selected, setSelected] = useState<SearchItem | null>(null);
  const [install, setInstall] = useState<InstallEvent | null>(null);
  const sections = [
    ...me.sections,
    ...(me.permissions.includes("tables.read") ? ["tables"] : []),
    ...(me.permissions.includes("reports.read") ? ["insights", "reports"] : []),
    ...(me.permissions.includes("mp_actions.read") ? ["factory"] : []),
    ...(me.permissions.includes("design.read") ||
    ["sales.read", "mp_actions.read"].every((p) => me.permissions.includes(p))
      ? ["editor"]
      : []),
  ] as Section[];
  const navigation: Section[][] = [
    ["home", "tasks"],
    ["products", "supply", "new-products"],
    ["factory", "editor", "feedback"],
    ["sales", "insights", "reports", "tables", "finance"],
    ["team", "autopilot"],
  ];
  const pins = navPins(me.prefs);
  const foldedGroups = Array.isArray(me.prefs.nav_groups)
    ? me.prefs.nav_groups.filter((v): v is string => typeof v === "string")
    : [];
  function togglePin(pin: NavPin) {
    const exists = pins.some((p) => p.id === pin.id);
    if (!exists && pins.length >= 8) {
      toast.info(v6.pinLimit);
      return;
    }
    update({
      nav_pins: exists ? pins.filter((p) => p.id !== pin.id) : [...pins, pin],
    });
  }
  const [sectionName, objectId] = pathname.split("/").slice(1);
  const section = (sectionName || "home") as Section;
  const activeTab = new URL(address, "https://platform.invalid").searchParams.get("tab");
  const seoSelected = section === "insights" && activeTab === "seo";
  const shopSelected = section === "settings" && activeTab === "site" && me.permissions.includes("site.read");
  const permitted = sectionName === "help" || sections.includes(section);
  const objectKind = (
    Object.keys(objectSection) as (keyof typeof objectSection)[]
  ).find((kind) => objectSection[kind] === section);
  const activeObject =
    objectId && objectKind
      ? { id: decodeURIComponent(objectId), kind: objectKind }
      : null;
  const tableTitle = useQuery({
    queryKey: ["platform", "tables", activeObject?.id, "detail"],
    enabled: permitted && section === "tables" && !!activeObject,
    queryFn: () =>
      result(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: activeObject!.id } },
        }),
      ),
    staleTime: 30_000,
  });
  const title =
    tableTitle.data?.name ||
    me.prefs.open_tabs.find(
      (t) => t.id === activeObject?.id && t.kind === activeObject?.kind,
    )?.title ||
    (shopSelected ? p12.settingsTabs.site : sectionName === "help" ? p23.help : s.sections[section]) ||
    s.unavailable;
  const tabPath = useCallback(
    (item: Parameters<typeof objectPath>[0]) =>
      me.prefs.object_paths?.[`${item.kind}:${item.id}`] || objectPath(item),
    [me.prefs.object_paths],
  );
  const openObject = useCallback(
    (item: SearchItem, path?: string) => {
      if (item.kind === "supplier" || item.kind === "purchase_order") {
        go(objectPath(item));
        return;
      }
      update({
        ...(path
          ? {
              object_paths: Object.fromEntries(
                [
                  ...Object.entries(me.prefs.object_paths ?? {}).filter(
                    ([key]) => key !== `${item.kind}:${item.id}`,
                  ),
                  [`${item.kind}:${item.id}`, path],
                ].slice(-20),
              ),
            }
          : {}),
        open_tabs: addTab(me.prefs.open_tabs, {
          id: item.id,
          kind: item.kind,
          title: item.title,
        }),
      });
      go(path || tabPath(item));
      setSelected(null);
    },
    [go, me.prefs.object_paths, me.prefs.open_tabs, tabPath, update],
  );
  useEffect(() => {
    const inspect = (event: Event) => {
      const task = (event as CustomEvent<Task>).detail;
      setSelected({ kind: "task", id: task.id, title: task.title });
    };
    window.addEventListener("platform:inspect-task", inspect);
    return () => window.removeEventListener("platform:inspect-task", inspect);
  }, []);
  const dismiss = useCallback(() => setSelected(null), []);
  const canNotice = me.permissions.includes("notifications.read");
  const jobs = useJobs(queue, go);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommand((value) => !value);
      }
      if (
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "b" &&
        !(event.target as HTMLElement)?.closest(
          "input,textarea,[contenteditable=true]",
        )
      ) {
        event.preventDefault();
        update({ collapsed: !me.prefs.collapsed });
      }
    };
    const beforeInstall = (event: Event) => {
      event.preventDefault();
      setInstall(event as InstallEvent);
    };
    const installed = () => setInstall(null);
    window.addEventListener("keydown", key);
    window.addEventListener("beforeinstallprompt", beforeInstall);
    window.addEventListener("appinstalled", installed);
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("beforeinstallprompt", beforeInstall);
      window.removeEventListener("appinstalled", installed);
    };
  }, [me.prefs.collapsed, update]);
  const pref = (
    <div className="profile-settings">
      <Switch
        label={p23.reduced}
        checked={me.prefs.reduced_motion ?? false}
        onChange={(reduced_motion) => update({ reduced_motion })}
      />
      <p className="small muted">{p23.reducedHint}</p>
      <div className="field">
        <span>{s.theme}</span>
        <Select
          label={s.theme}
          value={me.prefs.theme}
          options={Object.entries(s.themes).map(([value, label]) => ({
            value,
            label,
          }))}
          onChange={(theme) => update({ theme: theme as Prefs["theme"] })}
        />
      </div>
      <fieldset className="accent-picker">
        <legend>{copy3.accent}</legend>
        <div className="accent-options">
          {Object.entries(copy3.accents)
            .filter(([id]) => safeAccents.has(id))
            .map(([id, label]) => (
              <button
                className="accent-option"
                key={id}
                type="button"
                aria-pressed={displayAccent(me.prefs.accent) === id}
                onClick={() => update({ accent: id as Prefs["accent"] })}
              >
                <span
                  className={`accent-swatch swatch-${id}`}
                  aria-hidden="true"
                />
                <span>{label}</span>
              </button>
            ))}
        </div>
      </fieldset>
      <div className="field">
        <span>{copy3.density}</span>
        <Select
          label={copy3.density}
          value={me.prefs.density}
          options={Object.entries(copy3.densities).map(([value, label]) => ({
            value,
            label,
          }))}
          onChange={(density) =>
            update({ density: density as Prefs["density"] })
          }
        />
      </div>
      <p className="small muted" role="status">
        {saving ? s.saving : s.saved}
      </p>
      <Button onClick={() => go("/password")}>{s.passwordTitle}</Button>
      <Button onClick={() => void onLogout()}>{s.logout}</Button>
    </div>
  );
  return {
    me,
    pathname,
    go,
    update,
    address,
    connection,
    command,
    setCommand,
    dock,
    setDock,
    notifications,
    setNotifications,
    queue,
    setQueue,
    mobile,
    setMobile,
    create,
    setCreate,
    insightTask,
    setInsightTask,
    selected,
    setSelected,
    install,
    setInstall,
    sections,
    navigation,
    pins,
    foldedGroups,
    togglePin,
    sectionName,
    section,
    seoSelected,
    permitted,
    activeObject,
    title,
    tabPath,
    openObject,
    dismiss,
    canNotice,
    jobs,
    pref,
  };
}
