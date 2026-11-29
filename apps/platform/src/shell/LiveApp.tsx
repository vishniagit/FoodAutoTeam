import { DisplayProvider } from "../sections/settings/display-model";
import { FieldHelp } from "../help/FieldHelp";
import { fieldHelp } from "../help/field-copy";
import { effectiveRoles } from "./model";
import { announceTaskCreated } from "../sections/tasks/created";
import { useCompanyTypes, typeDefaults } from "../sections/automation/data";
import { k10 } from "../sections/automation/copy";
import { readFilters } from "../sections/tasks/queries";
import type { Task } from "../sections/tasks/model";
import { NavIcon, type NavId } from "../ui/NavIcon";
import { v6 } from "../i18n/v6";
import { navPins, panelWidth, type NavPin } from "./nav-prefs";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import AIAnswerHost from "../sections/ai/AIAnswer";
import { SlowRequest, SectionRequestNotice } from "./SlowRequest";
import { loadWithRetry, lazyWithRetry as lazy } from "../ui/lazyWithRetry";
import { ObjectTabs } from "../ui/ObjectTabs";
import { safeAccents, displayAccent } from "../ui/safe-accents";
import { useFocusVisibility } from "../ui/useFocusVisibility";
import { ScreenCache } from "../experience/ScreenCache";
import { ExperienceProvider } from "../experience/context";
import { Breadcrumbs, ScrollMemory } from "../experience/Navigation";
import { HelpCenter, SectionHelp } from "../help/Help";
import { p23 } from "../i18n/p23";
import { p12 } from "../i18n/p12";
import { adSearchCopy } from "../sections/ads-search/copy";
import { p22 } from "../i18n/p22";
const PeriodPicker = lazy(() => import("../ui/PeriodPicker"));
const Team = lazy(() => import("../sections/team/Team"));
import {
  Fragment,
  lazy as reactLazy,
  memo,
  Suspense,
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useRouter, useRouterState } from "@tanstack/react-router";
import { MotionConfig } from "motion/react";
import { Toaster, toast } from "sonner";
import {
  Search,
  Sparkles,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Layers,
  Pin,
  ChevronDown,
  Ellipsis,
} from "lucide-react";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { copy3 } from "../i18n/iteration3";
import {
  Button,
  IconButton,
  Input,
  Select,
  PageHeader,
  EmptyState,
  Skeleton,
  Avatar,
  Switch,
} from "../ui/primitives";
import { Dialog, Inspector, Popover } from "../ui/overlays";
import { JobQueuePanel, useJobs } from "./JobQueue";
import { jobCopy } from "./jobs-model";
import { SkipLink } from "./SkipLink";
import { Auth } from "./Auth";
const Commands = reactLazy(() =>
  loadWithRetry(() => import("./Commands")).then((m) => ({
    default: m.Commands,
  })),
);
import { Registry, Details, SectionStub, QueryState } from "./Screens";
const Products = memo(lazy(() => import("../sections/products/Products")));
const Finance = lazy(() => import("../sections/finance/Finance"));
import { useLiveEvents } from "./events";
import { usePrefs } from "./preferences";
import {
  ApiError,
  getMe,
  result,
  sessionKey,
  safeReturn,
  addTab,
  objectPath,
  objectSection,
  type Me,
  type Prefs,
  type SearchItem,
} from "./model";
import Notifications from "./Notifications";
import Assistant from "./Assistant";
import { PanelPreferences, SidePanel } from "../ui/SidePanel";
import { mobileCopy as m } from "../i18n/mobile";
import "./shell.css";
import "./mobile.css";
import { InteractionHost } from "../ui/InteractionHost";

const Feedback = lazy(() => import("../sections/feedback/Feedback"));
const Supply = lazy(() => import("../sections/supply/Supply"));
const SettingsScreen = lazy(() => import("../sections/settings/Settings"));
const Sales = lazy(() => import("../sections/sales/Sales"));
const Day = lazy(() => import("../sections/day/Day"));
const Tasks = lazy(() => import("../sections/tasks/Tasks"));
const TaskInspector = lazy(() => import("../sections/tasks/TaskInspector"));
const TaskDetails = lazy(() => import("../sections/tasks/TaskDetails"));
const Tables = lazy(() => import("../sections/tables/Tables"));
const Insights = lazy(() => import("../sections/insights/Insights"));
const Reports = lazy(() => import("../sections/reports/Reports"));
const Factory = lazy(() => import("../sections/factory/Factory"));
const Packaging = lazy(() => import("../sections/new-products/Packaging"));
const NewProducts = lazy(() => import("../sections/new-products/NewProducts"));
const Editor = lazy(() => import("../sections/editor/EditorModes"));
const Autopilot = lazy(() => import("../sections/autopilot/Autopilot"));

type Section = Exclude<NavId, "help">;
type InstallEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: string }>;
};

export default function LiveApp() {
  useFocusVisibility();
  const client = useQueryClient();
  const router = useRouter();
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const [expired, setExpired] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [hasInvite, setHasInvite] = useState(() =>
    new URLSearchParams(location.hash.slice(1)).has("setup"),
  );
  const me = useQuery<Me | null>({
    queryKey: sessionKey,
    queryFn: getMe,
    retry: false,
    staleTime: 60_000,
  });
  const go = useCallback((path: string) => {
    if (!path.startsWith("?")) return router.history.push(path);
    const params = new URLSearchParams(location.search);
    new URLSearchParams(path.slice(1)).forEach((value, key) => params.set(key, value));
    router.history.push(`${location.pathname}?${params}`);
  }, [router]);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, []);
  useEffect(() => {
    const check = (event: Event) => {
      const code = (event as CustomEvent<number>).detail;
      if (code === 403) {
        void client.invalidateQueries({ queryKey: sessionKey });
        return;
      }
      if (!client.getQueryData<Me>(sessionKey)) return;
      setExpired(true);
      void client.cancelQueries({ queryKey: ["platform"] });
      client.removeQueries({ queryKey: ["platform"] });
      client.setQueryData(sessionKey, null);
      if (!location.pathname.startsWith("/auth/"))
        router.history.replace(
          `/login?returnTo=${encodeURIComponent(safeReturn(location.pathname + location.search))}`,
        );
    };
    window.addEventListener("platform:auth-check", check);
    return () => window.removeEventListener("platform:auth-check", check);
  }, [client, router]);
  useEffect(() => {
    if (
      me.isError &&
      me.error instanceof ApiError &&
      me.error.status === 401 &&
      !pathname.startsWith("/auth/") &&
      pathname !== "/login"
    )
      router.history.replace(
        `/login?returnTo=${encodeURIComponent(safeReturn(pathname + location.search))}`,
      );
    if (me.data && !hasInvite && (pathname === "/login" || pathname === "/"))
      router.history.replace(
        safeReturn(new URLSearchParams(location.search).get("returnTo")),
      );
  }, [me.isError, me.error, me.data, pathname, router, hasInvite]);
  const auth =
    hasInvite || pathname === "/auth/setup" || pathname === "/accept-invite"
      ? "setup"
      : pathname === "/password" && me.data
        ? "password"
        : "login";
  const onDone = () => {
    setExpired(false);
    setHasInvite(false);
    go(safeReturn(new URLSearchParams(location.search).get("returnTo")));
  };
  return (
    <MotionConfig reducedMotion="user">
      {(!online || (me.isError && !(me.error instanceof ApiError))) &&
      !me.data ? (
        <main className="auth-page" id="content">
          <section className="auth-card">
            <h1>{s.offline}</h1>
            <p>{s.offlineHint}</p>
            <Button onClick={() => void me.refetch()}>{s.retry}</Button>
          </section>
        </main>
      ) : auth === "setup" ||
        auth === "password" ||
        (!me.data &&
          (pathname === "/login" ||
            (me.error instanceof ApiError && me.error.status === 401))) ? (
        <Auth mode={auth} onDone={onDone} expired={expired} />
      ) : me.data ? (
        <Workspace
          me={me.data}
          pathname={pathname}
          go={go}
          onLogout={async () => {
            try {
              await result(api.POST("/auth/logout"));
              await client.cancelQueries();
              client.clear();
              client.setQueryData(sessionKey, null);
              setExpired(false);
              go("/login");
            } catch {
              toast.error(s.networkError);
            }
          }}
        />
      ) : (
        <main className="auth-page" id="content">
          <section className="auth-card">
            <h1>{s.brand}</h1>
            <QueryState
              pending={me.isPending}
              error={me.error}
              retry={() => void me.refetch()}
            />
          </section>
        </main>
      )}
      <Toaster richColors closeButton position="bottom-right" />
      {me.data && <InteractionHost me={me.data} go={go} />}
      {me.data && <AIAnswerHost />}
    </MotionConfig>
  );
}

function Workspace({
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
  return (
    <DisplayProvider value={me.display_settings ?? {}}>
    <PanelPreferences.Provider
      value={{
        width: panelWidth(me.prefs.panel_width),
        save: (width) => update({ panel_width: width }),
      }}
    >
      <ExperienceProvider
        me={me}
        address={address}
        go={go}
        inspect={setSelected}
        open={openObject}
        dismiss={dismiss}
      >
        <SkipLink>{p23.skipToContent}</SkipLink>
        <div
          className={`app-shell live-shell ${me.prefs.collapsed ? "collapsed" : ""} ${mobile ? "mobile-nav-open" : ""}`}
        >
          <aside className="sidebar">
            <div className="sidebar-inner">
              <div className="brand">
                <span className="brand-symbol">
                  s<span>·</span>
                </span>
                {!me.prefs.collapsed && (
                  <Popover
                    title={v6.organization}
                    trigger={
                      <button
                        className="workspace-switch"
                        title={v6.organization}
                      >
                        <strong>{s.brand}</strong>
                        <ChevronDown size={14} />
                      </button>
                    }
                  >
                    <p>{v6.organization}</p>
                    <p className="muted small">
                      {me.name} · {me.available_roles[me.roles[0]]}
                    </p>
                  </Popover>
                )}
              </div>
              <button
                className="sidebar-search"
                aria-label={
                  me.prefs.collapsed ? s.search : `${s.search} Ctrl K`
                }
                title={s.search}
                onClick={() => setCommand(true)}
              >
                <Search size={18} />
                {!me.prefs.collapsed && (
                  <>
                    <span>{s.search}</span> <kbd aria-hidden="true">Ctrl K</kbd>
                  </>
                )}
              </button>
              <nav aria-label={s.navigation}>
                {!!pins.length && (
                  <div className="live-nav-group nav-favorites">
                    {!me.prefs.collapsed && (
                      <p className="live-nav-group-label">{v6.favorites}</p>
                    )}
                    {pins
                      .filter((pin) =>
                        sections.includes(pin.section as Section),
                      )
                      .map((pin) => (
                        <div className="live-nav-row" key={pin.id}>
                          <a
                            href={pin.path}
                            className={`nav-item ${pathname === pin.path ? "active" : ""}`}
                            title={
                              pin.title || s.sections[pin.section as Section]
                            }
                            onClick={(event) => {
                              event.preventDefault();
                              go(pin.path);
                            }}
                          >
                            <NavIcon
                              id={pin.section}
                              size={me.prefs.collapsed ? 24 : 20}
                            />
                            {!me.prefs.collapsed && (
                              <span>
                                {pin.title ||
                                  s.sections[pin.section as Section]}
                              </span>
                            )}
                          </a>
                          {!me.prefs.collapsed && (
                            <IconButton
                              label={`${v6.unpin}: ${pin.title || s.sections[pin.section as Section]}`}
                              onClick={() => togglePin(pin)}
                            >
                              <Pin size={14} />
                            </IconButton>
                          )}
                        </div>
                      ))}
                  </div>
                )}
                {navigation.map((items, index) => {
                  const visible = items.filter((id) => sections.includes(id));
                  if (!visible.length) return null;
                  const folded = foldedGroups.includes(String(index));
                  return (
                    <div className="live-nav-group" key={index}>
                      {!me.prefs.collapsed && (
                        <button
                          className="live-nav-group-label nav-group-toggle"
                          aria-expanded={!folded}
                          onClick={() =>
                            update({
                              nav_groups: folded
                                ? foldedGroups.filter(
                                    (g) => g !== String(index),
                                  )
                                : [...foldedGroups, String(index)],
                            })
                          }
                        >
                          {s.navigationGroups[index]}
                          <ChevronDown
                            size={12}
                            className={folded ? "nav-folded" : ""}
                          />
                        </button>
                      )}
                      {(!folded || me.prefs.collapsed) &&
                        visible.map((id) => (
                          <Fragment key={id}>
                          <div className="live-nav-row">
                            <Link
                              to="/$section"
                              params={{ section: id }}
                              activeOptions={id === "insights" && seoSelected ? { exact: true, includeSearch: true } : undefined}
                              className={`nav-item ${section === id && !seoSelected ? "active" : ""}`}
                              aria-current={section === id && !seoSelected ? "page" : undefined}
                              aria-label={s.sections[id]}
                              title={s.sections[id]}
                              onClick={() => setMobile(false)}
                            >
                              <NavIcon
                                id={id}
                                size={me.prefs.collapsed ? 24 : 20}
                              />
                              {!me.prefs.collapsed && (
                                <span>{s.sections[id]}</span>
                              )}
                            </Link>
                            {!me.prefs.collapsed && (
                              <IconButton
                                label={`${pins.some((p) => p.id === id) ? v6.unpin : v6.pin}: ${s.sections[id]}`}
                                onClick={() =>
                                  togglePin({
                                    id,
                                    section: id,
                                    title: s.sections[id],
                                    path: `/${id}`,
                                  })
                                }
                              >
                                <Pin size={14} />
                              </IconButton>
                            )}
                          </div>
                          {id === "insights" && me.permissions.includes("sales.read") && (
                            <div className="live-nav-row">
                              <a href="/insights?tab=seo" className={`nav-item ${seoSelected ? "active" : ""}`}
                                aria-current={seoSelected ? "page" : undefined} title={adSearchCopy.seo}
                                aria-label={adSearchCopy.seo} onClick={event => {
                                  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                                  event.preventDefault(); setMobile(false); go("/insights?tab=seo");
                                }}>
                                <Search size={me.prefs.collapsed ? 24 : 20} />
                                {!me.prefs.collapsed && <span>{adSearchCopy.seo}</span>}
                              </a>
                            </div>
                          )}
                          </Fragment>
                        ))}
                    </div>
                  );
                })}
              </nav>
              <div className="sidebar-bottom">
                <Button
                  variant="ghost"
                  className="nav-item"
                  title={p23.help}
                  aria-label={p23.help}
                  onClick={() => go("/help")}
                >
                  <NavIcon id="help" size={me.prefs.collapsed ? 24 : 20} />
                  {!me.prefs.collapsed && p23.help}
                </Button>
                {sections.includes("settings") && (
                  <Link
                    to="/$section"
                    params={{ section: "settings" }}
                    className={`nav-item ${section === "settings" ? "active" : ""}`}
                    aria-current={section === "settings" ? "page" : undefined}
                    aria-label={s.sections.settings}
                    title={s.sections.settings}
                    onClick={() => setMobile(false)}
                  >
                    <NavIcon
                      id="settings"
                      size={me.prefs.collapsed ? 24 : 20}
                    />
                    {!me.prefs.collapsed && <span>{s.sections.settings}</span>}
                  </Link>
                )}
                <Button
                  variant="ghost"
                  aria-label={me.prefs.collapsed ? s.expand : s.collapse}
                  onClick={() => update({ collapsed: !me.prefs.collapsed })}
                >
                  {me.prefs.collapsed ? (
                    <PanelLeftOpen size={18} />
                  ) : (
                    <PanelLeftClose size={18} />
                  )}
                  {!me.prefs.collapsed && s.collapse}
                </Button>
                <Popover
                  title={s.profile}
                  trigger={
                    <Button
                      className="sidebar-profile"
                      aria-label={me.prefs.collapsed ? s.profile : undefined}
                    >
                      <span aria-hidden="true">
                        <Avatar name={me.name || s.profile} />
                      </span>
                      {!me.prefs.collapsed && (
                        <span>
                          <strong>{me.name || s.profile}</strong>
                          <small>
                            {me.available_roles[me.roles[0]] || s.profile}
                          </small>
                          <span className="sr-only">{s.profile}</span>
                        </span>
                      )}
                    </Button>
                  }
                >
                  {pref}
                </Popover>
              </div>
            </div>
          </aside>
          <div className="main-shell">
            <header className="topbar">
              <IconButton
                label={s.menu}
                className="mobile-menu"
                aria-expanded={mobile}
                aria-controls="mobile-navigation"
                onClick={() => setMobile((value) => !value)}
              >
                <PanelLeftOpen size={18} />
              </IconButton>
              <button
                className="global-search topbar-search"
                title={s.search}
                onClick={() => setCommand(true)}
              >
                <Search size={16} />
                <span>{s.search}</span> <kbd aria-hidden="true">Ctrl K</kbd>
              </button>
              <ObjectTabs
                tabs={me.prefs.open_tabs}
                path={tabPath}
                pathname={pathname}
                go={go}
                close={(tab) => {
                  const open_tabs = me.prefs.open_tabs.filter(
                    (t) => t.kind !== tab.kind || t.id !== tab.id,
                  );
                  update({ open_tabs });
                  if (tabPath(tab).split("?")[0] === pathname)
                    go(open_tabs.length ? tabPath(open_tabs.at(-1)!) : "/home");
                }}
              />
              {activeObject &&
                ["table", "report"].includes(activeObject.kind) && (
                  <IconButton
                    label={
                      pins.some(
                        (p) =>
                          p.id === `${activeObject.kind}:${activeObject.id}`,
                      )
                        ? v6.unpin
                        : v6.pin
                    }
                    onClick={() =>
                      togglePin({
                        id: `${activeObject.kind}:${activeObject.id}`,
                        title,
                        path: pathname,
                        section,
                      })
                    }
                  >
                    <Pin size={16} />
                  </IconButton>
                )}
              {connection === "connected" && (
                <span className="connection" role="status">{s.connected}</span>
              )}
              <Button
                aria-label={jobs.data ? jobCopy.badge(jobs.data.active) : `${s.queue}: ${s.noData}`}
                title={s.queue}
                onClick={() => setQueue(true)}
              >
                <Layers size={16} />
                {jobs.data ? jobs.data.active : s.noData}
              </Button>
              {canNotice && (
                <Notifications
                  subject={me.id}
                  connection={connection}
                  open={notifications}
                  setOpen={(value) => {
                    setNotifications(value);
                    if (value) setDock(false);
                  }}
                  go={go}
                  quiet={
                    dock || !!selected || queue || command || mobile || create
                  }
                />
              )}
              <Button
                aria-expanded={dock}
                aria-label={s.assistant}
                className="ai-toggle"
                onClick={() => {
                  setDock((value) => !value);
                  setNotifications(false);
                }}
              >
                <Sparkles size={16} />
                {s.assistant}
              </Button>
            </header>
            {connection === "offline" && (
              <div className="connection-banner" role="status">
                {s.offline} · {s.offlineHint}
              </div>
            )}
            <div className="content-with-dock">
              <main id="content" tabIndex={-1}>
                <ScrollMemory />
                <Breadcrumbs />
                {permitted && <SectionHelp section={section} address={address} />}
                <ScreenCache
                  screen={address}
                  identity={`${me.id}:${me.permissions.join(",")}`}
                >
                  <ErrorBoundary key={address}>
                    <Suspense fallback={<SlowRequest />}>
                      <SectionRequestNotice section={section} />
                      {(![
                        "home",
                        "products",
                        "feedback",
                        "factory",
                        "editor",
                        "insights",
                      ].includes(section) ||
                        (activeObject && activeObject.kind !== "product")) && (
                        <PageHeader
                          title={title}
                          subtitle=""
                          action={
                            activeObject && section === "tables" ? (
                              <IconButton
                                label={s.inspect}
                                onClick={() =>
                                  setSelected({ ...activeObject, title })
                                }
                              >
                                <PanelRightOpen size={18} />
                              </IconButton>
                            ) : activeObject &&
                              activeObject.kind !== "knowledge" ? (
                              <Button
                                onClick={() =>
                                  setSelected({ ...activeObject, title })
                                }
                              >
                                {s.inspect}
                              </Button>
                            ) : undefined
                          }
                        />
                      )}
                      {!permitted ? (
                        <EmptyState
                          title={s.unavailable}
                          reason={s.forbidden}
                          action={<Button onClick={() => go("/home")}>{s.sections.home}</Button>}
                        />
                      ) : sectionName === "help" ? (
                        <HelpCenter />
                      ) : section === "tables" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Tables
                            me={me}
                            id={activeObject?.id}
                            select={openObject}
                            go={go}
                          />
                        </Suspense>
                      ) : section === "insights" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Insights
                            me={me}
                            go={go}
                            create={(context) => {
                              setInsightTask(context);
                              setCreate(true);
                            }}
                          />
                        </Suspense>
                      ) : section === "reports" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Reports
                            me={me}
                            id={activeObject?.id}
                            select={openObject}
                            go={go}
                          />
                        </Suspense>
                      ) : section === "team" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Team
                            me={me}
                            id={activeObject?.id}
                            select={openObject}
                            go={go}
                          />
                        </Suspense>
                      ) : activeObject ? (
                        <section
                          className={
                            activeObject.kind === "product"
                              ? "product-page"
                              : "panel"
                          }
                        >
                          <Suspense fallback={<SlowRequest />}>
                            {activeObject.kind === "task" ? (
                              <TaskDetails
                                key={activeObject.id}
                                id={activeObject.id}
                                select={openObject}
                              />
                            ) : (
                              <Details item={activeObject} />
                            )}
                          </Suspense>
                        </section>
                      ) : section === "home" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Day me={me} select={openObject} go={go} />
                        </Suspense>
                      ) : section === "tasks" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Tasks
                            me={me}
                            update={update}
                            select={openObject}
                            inspect={setSelected}
                            create={() => setCreate(true)}
                          />
                        </Suspense>
                      ) : section === "sales" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Sales me={me} update={update} select={openObject} />
                        </Suspense>
                      ) : section === "feedback" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Feedback me={me} update={update} />
                        </Suspense>
                      ) : section === "editor" &&
                        new URL(address, location.origin).searchParams.get(
                          "tab",
                        ) === "packaging" &&
                        me.permissions.includes("design.read") ? (
                        <Suspense fallback={<SlowRequest />}>
                          <PageHeader
                            title={p22.packaging}
                            subtitle=""
                            action={
                              <Button onClick={() => go("/editor")}>
                                {p22.editor}
                              </Button>
                            }
                          />
                          <Packaging me={me} />
                        </Suspense>
                      ) : section === "editor" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Editor
                            me={me}
                            action={
                              <Button
                                onClick={() => go("/editor?tab=packaging")}
                              >
                                {p22.packaging}
                              </Button>
                            }
                          />
                        </Suspense>
                      ) : section === "products" ? (
                        <Products
                          me={me}
                          select={openObject}
                          inspect={setSelected}
                        />
                      ) : section === "factory" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Factory key={address} me={me} />
                        </Suspense>
                      ) : section === "finance" ? (
                        <Finance me={me} />
                      ) : ["products", "tasks", "tables", "reports"].includes(
                          section,
                        ) ? (
                        <Registry
                          section={
                            section as
                              "products" | "tasks" | "tables" | "reports"
                          }
                          select={openObject}
                          inspect={setSelected}
                        />
                      ) : section === "supply" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Supply key={address} me={me} select={openObject} />
                        </Suspense>
                      ) : section === "new-products" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <NewProducts me={me} go={go} />
                        </Suspense>
                      ) : section === "settings" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <SettingsScreen
                            key={pathname}
                            me={me}
                            profile={pref}
                            openAutopilot={() => go("/autopilot")}
                          />
                        </Suspense>
                      ) : section === "autopilot" ? (
                        <Suspense fallback={<SlowRequest />}>
                          <Autopilot me={me} select={openObject} />
                        </Suspense>
                      ) : (
                        <SectionStub section={section} />
                      )}
                      {install && (
                        <Button
                          onClick={() => {
                            void install
                              .prompt()
                              .then(() => install.userChoice)
                              .then(() => setInstall(null));
                          }}
                        >
                          {s.install}
                        </Button>
                      )}
                    </Suspense>
                  </ErrorBoundary>
                </ScreenCache>
              </main>
            </div>
          </div>
        </div>
        <nav className="mobile-tabbar" aria-label={v6.workspace}>
          {(["home", "tasks", "products", "sales"] as const)
            .filter((id) => sections.includes(id))
            .map((id) => (
              <button
                key={id}
                aria-current={section === id ? "page" : undefined}
                onClick={() => {
                  go(`/${id}`);
                  setMobile(false);
                }}
              >
                <NavIcon id={id} />
                <span>{s.sections[id]}</span>
              </button>
            ))}
          <button aria-expanded={mobile} onClick={() => setMobile(!mobile)}>
            <Ellipsis size={20} />
            <span>{v6.more}</span>
          </button>
        </nav>
        {command && (
          <Suspense fallback={<Skeleton rows={3} />}>
            <Commands
              open
              close={() => setCommand(false)}
              sections={sections}
              go={go}
              select={openObject}
              update={update}
              me={me}
              create={
                me.permissions.includes("tasks.write")
                  ? () => setCreate(true)
                  : undefined
              }
            />
          </Suspense>
        )}
        {selected?.kind === "task" ? (
          <Suspense fallback={<SlowRequest />}>
            <TaskInspector
              key={selected.id}
              id={selected.id}
              title={selected.title}
              close={() => setSelected(null)}
              select={openObject}
            />
          </Suspense>
        ) : (
          <Inspector
            open={!!selected}
            onOpenChange={(value) => {
              if (!value) setSelected(null);
            }}
            title={selected?.title || s.inspect}
            href={selected ? objectPath(selected) : undefined}
            onFullPage={selected ? () => openObject(selected) : undefined}
          >
            {selected && (
              <>
                <Suspense fallback={<SlowRequest />}>
                  <Details item={selected} />
                </Suspense>
                <Button onClick={() => openObject(selected)}>{s.open}</Button>
              </>
            )}
          </Inspector>
        )}
        <Assistant
          me={me}
          open={dock}
          close={() => setDock(false)}
          pathname={pathname}
          title={
            activeObject
              ? `${s.sections[section]} → ${title === s.sections[section] ? activeObject.id : title}`
              : title
          }
        />
        <SidePanel
          open={mobile}
          close={() => setMobile(false)}
          title={m.menu}
          description={s.brand}
          className="mobile-navigation"
        >
          <nav aria-label={s.navigation}>
            {[...navigation.flat(), "settings" as const]
              .filter((id) => sections.includes(id))
              .map((id) => (
                <Button
                  key={id}
                  className={`nav-item ${section === id ? "active" : ""}`}
                  aria-current={section === id ? "page" : undefined}
                  onClick={() => {
                    go(`/${id}`);
                    setMobile(false);
                  }}
                >
                  <NavIcon id={id} />
                  {s.sections[id]}
                </Button>
              ))}
            <Button
              className="nav-item"
              onClick={() => {
                go("/help");
                setMobile(false);
              }}
            >
              <NavIcon id="help" />
              {p23.help}
            </Button>
          </nav>
          {pref}
        </SidePanel>
        <Dialog
          open={queue}
          onOpenChange={setQueue}
          title={jobCopy.title}
          description={jobCopy.description}
        >
          <JobQueuePanel query={jobs} open={queue} go={go} close={() => setQueue(false)} />
        </Dialog>
        <CreateTask
          key={insightTask?.sku_id}
          context={insightTask}
          open={create}
          close={() => {
            setCreate(false);
            setInsightTask(undefined);
          }}
          me={me}
          created={(item) => {
            setCreate(false);
            setInsightTask(undefined);
            setSelected(item);
          }}
        />
      </ExperienceProvider>
    </PanelPreferences.Provider>
    </DisplayProvider>
  );
}

function CreateTask({
  context,
  open,
  close,
  me,
  created,
}: {
  context?: { sku_id: string; title: string };
  open: boolean;
  close: () => void;
  me: Me;
  created: (item: SearchItem) => void;
}) {
  const [due, setDue] = useState("");
  const types = useCompanyTypes(false, open);
  const [typeCode, setTypeCode] = useState(""),
    [priority, setPriority] = useState<"normal" | "high">("normal");
  const [assignee, setAssignee] = useState("self"),
    [role, setRole] = useState(effectiveRoles(me)[0]);
  const people = useQuery({
    queryKey: ["platform", "tasks", "filters"],
    queryFn: readFilters,
    enabled: open,
  });
  const client = useQueryClient();
  const [pending, setPending] = useState(false),
    [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const task = await result(
        api.POST("/v3/tasks", {
          body: {
            title: String(fields.get("title")),
            ...(context ? { sku_id: context.sku_id } : {}),
            due_on: due || null,
            role,
            assignee_id:
              assignee === "self"
                ? (people.data?.people?.find((p) => p.is_self)?.id ?? null)
                : assignee === "none"
                  ? null
                  : assignee,
            priority,
            type_code: typeCode || null,
          },
        }),
      );
      created({ kind: "task", id: task.id, title: task.title });
      await announceTaskCreated(client, task);
    } catch {
      setError(s.failed);
    } finally {
      setPending(false);
    }
  }
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={s.createTask}
      description={s.tasks}
    >
      <form className="live-form" onSubmit={(event) => void submit(event)}>
        <Input
          name="title"
          defaultValue={context?.title}
          label={s.taskTitle}
          labelAside={<FieldHelp title={s.taskTitle} text={fieldHelp.taskResult} />}
          required
          minLength={3}
          maxLength={200}
        />
        <Select
          label={k10.type}
          labelAside={<FieldHelp title={k10.type} text={fieldHelp.taskType} />}
          value={typeCode || "none"}
          disabled={!types.data || pending}
          options={[
            { value: "none", label: k10.noType },
            ...(types.data?.items ?? [])
              .filter(
                (type) =>
                  me.permissions.includes("team.write") ||
                  effectiveRoles(me).includes(type.role),
              )
              .map((type) => ({ value: type.code, label: type.name })),
          ]}
          onChange={(value) => {
            const type = types.data?.items.find((type) => type.code === value);
            const defaults = typeDefaults(type);
            setTypeCode(type?.code ?? "");
            setRole(defaults.role || effectiveRoles(me)[0]);
            setPriority(defaults.priority);
            setDue(defaults.due_on);
            setAssignee("none");
          }}
        />
        <Suspense fallback={<Skeleton rows={3} />}>
          <PeriodPicker
            mode="date"
            name="due_on"
            label={s.due}
            value={due}
            onChange={setDue}
          />
        </Suspense>
        <Select
          label={v6.assignee}
          value={assignee}
          onChange={setAssignee}
          options={[
            { value: "self", label: v6.mine },
            { value: "none", label: v6.nobody },
            ...(people.data?.people
              ?.filter((p) => !p.is_self)
              .map((p) => ({ value: p.id, label: p.name })) ?? []),
          ]}
        />
        <Select
          label={v6.role}
          value={role}
          onChange={setRole}
          options={(me.permissions.includes("team.write")
            ? Object.keys(me.available_roles)
            : effectiveRoles(me)
          ).map((value) => ({
            value,
            label: me.available_roles[value] || value,
          }))}
        />
        <Select
          label={k10.priority}
          value={priority}
          onChange={(value) => setPriority(value as "normal" | "high")}
          options={Object.entries(k10.priorities).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <QueryState
          pending={types.isPending}
          error={types.error}
          retry={() => void types.refetch()}
        />
        <QueryState
          pending={people.isPending}
          error={people.error}
          retry={() => void people.refetch()}
        />
        {error && <p role="alert">{error}</p>}
        <Button
          type="submit"
          variant="primary"
          disabled={pending || people.isPending || people.isError}
        >
          {s.create}
        </Button>
      </form>
    </Dialog>
  );
}

import "./v6.css";
