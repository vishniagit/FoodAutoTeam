import PeriodPicker from "../ui/PeriodPicker";
const Team = lazy(() => import("../sections/team/Team"));
import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useRouter, useRouterState } from "@tanstack/react-router";
import { MotionConfig } from "motion/react";
import { Toaster, toast } from "sonner";
import {
  Bell,
  MessageSquare,
  Search,
  Sparkles,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  X,
  Layers,
  House,
  Package,
  CheckSquare,
  BarChart3,
  Wallet,
  Settings,
  Users,
  Truck,
  Lightbulb,
  Zap,
  Table2,
  FileChartColumn,
  Pin,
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
} from "../ui/primitives";
import { Dialog, Inspector, Popover } from "../ui/overlays";
import { Auth } from "./Auth";
import { Commands } from "./Commands";
import { Registry, Details, SectionStub, QueryState } from "./Screens";
import Products from "../sections/products/Products";
import Finance from "../sections/finance/Finance";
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
import { date } from "../lib/format";
import "./shell.css";

const Feedback = lazy(() => import("../sections/feedback/Feedback"));
const Supply = lazy(() => import("../sections/supply/Supply"));
const SettingsScreen = lazy(() => import("../sections/settings/Settings"));
const Sales = lazy(() => import("../sections/sales/Sales"));
const Day = lazy(() => import("../sections/day/Day"));
const Tasks = lazy(() => import("../sections/tasks/Tasks"));
const TaskDetails = lazy(() => import("../sections/tasks/TaskDetails"));
const Tables = lazy(() => import("../sections/tables/Tables"));
const Reports = lazy(() => import("../sections/reports/Reports"));
const Factory = lazy(() => import("../sections/factory/Factory"));
const NewProducts = lazy(() => import("../sections/new-products/NewProducts"));
const Editor = lazy(() => import("../sections/editor/Editor"));
const Autopilot = lazy(() => import("../sections/autopilot/Autopilot"));

const icons = {
  home: House,
  tasks: CheckSquare,
  products: Package,
  sales: BarChart3,
  feedback: MessageSquare,
  supply: Truck,
  finance: Wallet,
  settings: Settings,
  "new-products": Lightbulb,
  team: Users,
  autopilot: Zap,
  tables: Table2,
  reports: FileChartColumn,
  factory: Sparkles,
  editor: Layers,
};
type Section = keyof typeof icons;
type InstallEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: string }>;
};

export default function LiveApp() {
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
  const go = (path: string) => router.history.push(path);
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
  const client = useQueryClient();
  const { update, saving } = usePrefs(me);
  const connection = useLiveEvents(me.id);
  const [command, setCommand] = useState(false),
    [dock, setDock] = useState(false),
    [notifications, setNotifications] = useState(false);
  const [queue, setQueue] = useState(false),
    [mobile, setMobile] = useState(false),
    [create, setCreate] = useState(false);
  const [selected, setSelected] = useState<SearchItem | null>(null);
  const [install, setInstall] = useState<InstallEvent | null>(null);
  const [noticePermission, setNoticePermission] = useState(
    "Notification" in window ? Notification.permission : "unsupported",
  );
  const sections = [
    ...me.sections,
    ...(me.permissions.includes("tables.read") ? ["tables"] : []),
    ...(me.permissions.includes("reports.read") ? ["reports"] : []),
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
    ["sales", "reports", "tables", "finance"],
    ["team", "autopilot"],
  ];
  const [sectionName, objectId] = pathname.split("/").slice(1);
  const section = (sectionName || "home") as Section;
  const permitted = sections.includes(section);
  const objectKind = (
    Object.keys(objectSection) as (keyof typeof objectSection)[]
  ).find((kind) => objectSection[kind] === section);
  const activeObject =
    objectId && objectKind
      ? { id: decodeURIComponent(objectId), kind: objectKind }
      : null;
  const title =
    me.prefs.open_tabs.find(
      (t) => t.id === activeObject?.id && t.kind === activeObject?.kind,
    )?.title ||
    s.sections[section] ||
    s.unavailable;
  function openObject(item: SearchItem) {
    update({
      open_tabs: addTab(me.prefs.open_tabs, {
        id: item.id,
        kind: item.kind,
        title: item.title,
      }),
    });
    go(objectPath(item));
    setSelected(null);
  }
  const canNotice = me.permissions.includes("notifications.read");
  const health = useQuery({
    queryKey: ["platform", "health"],
    queryFn: () => result(api.GET("/v3/health")),
  });
  const summary = useQuery({
    queryKey: ["platform", "notifications", "summary"],
    enabled: canNotice,
    queryFn: () => result(api.GET("/notifications/inbox/summary")),
  });
  const inbox = useQuery({
    queryKey: ["platform", "notifications", "inbox"],
    enabled: canNotice && notifications,
    queryFn: () => result(api.GET("/notifications/inbox")),
  });
  const ai = useQuery({
    queryKey: ["platform", "ai"],
    enabled: canNotice && (queue || dock),
    queryFn: () => result(api.GET("/v3/settings/ai")),
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommand((value) => !value);
      }
      if (event.key === "Escape") {
        setMobile(false);
        setDock(false);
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
  }, []);
  const pref = (
    <div className="profile-settings">
      <Select
        label={s.theme}
        value={me.prefs.theme}
        options={Object.entries(s.themes).map(([value, label]) => ({
          value,
          label,
        }))}
        onChange={(theme) => update({ theme: theme as Prefs["theme"] })}
      />
      <fieldset className="accent-picker">
        <legend>{copy3.accent}</legend>
        <div className="accent-options">
          {Object.entries(copy3.accents).map(([id, label]) => (
            <button
              className="accent-option"
              key={id}
              type="button"
              aria-pressed={me.prefs.accent === id}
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
      <Select
        label={copy3.density}
        value={me.prefs.density}
        options={Object.entries(copy3.densities).map(([value, label]) => ({
          value,
          label,
        }))}
        onChange={(density) => update({ density: density as Prefs["density"] })}
      />
      <Select
        label={copy3.direction}
        value={me.prefs.direction}
        options={Object.entries(copy3.directions).map(([value, label]) => ({
          value,
          label,
        }))}
        onChange={(direction) =>
          update({ direction: direction as Prefs["direction"] })
        }
      />
      <p className="small muted" role="status">
        {saving ? s.saving : s.saved}
      </p>
      <Button onClick={() => go("/password")}>{s.passwordTitle}</Button>
      <Button onClick={() => void onLogout()}>{s.logout}</Button>
    </div>
  );
  return (
    <>
      <a className="skip-link" href="#content">
        {s.open}
      </a>
      <div
        className={`app-shell live-shell ${me.prefs.collapsed ? "collapsed" : ""} ${mobile ? "mobile-nav-open" : ""}`}
      >
        <aside className="sidebar">
          <div className="sidebar-inner">
            <div className="brand">
              <span className="brand-symbol">
                s<span>·</span>
              </span>
              {!me.prefs.collapsed && <strong>{s.brand}</strong>}
            </div>
            <nav aria-label={s.navigation}>
              {navigation.map((items, index) => {
                const visible = items.filter((id) => sections.includes(id));
                if (!visible.length) return null;
                return (
                  <div className="live-nav-group" key={index}>
                    {!me.prefs.collapsed && (
                      <p className="live-nav-group-label">
                        {s.navigationGroups[index]}
                      </p>
                    )}
                    {visible.map((id) => {
                      const Icon = icons[id];
                      return (
                        <div
                          className={`live-nav-row ${me.prefs.pinned_sections.includes(id as Me["sections"][number]) ? "p3-pinned" : ""}`}
                          key={id}
                        >
                          <Link
                            to="/$section"
                            params={{ section: id }}
                            className={`nav-item ${section === id ? "active" : ""}`}
                            aria-current={section === id ? "page" : undefined}
                            aria-label={s.sections[id]}
                            title={s.sections[id]}
                            onClick={() => setMobile(false)}
                          >
                            <Icon size={20} />
                            {!me.prefs.collapsed && (
                              <span>{s.sections[id]}</span>
                            )}
                          </Link>
                          {!me.prefs.collapsed &&
                            me.sections.includes(
                              id as Me["sections"][number],
                            ) && (
                              <IconButton
                                label={`${me.prefs.pinned_sections.includes(id as Me["sections"][number]) ? s.unpin : s.pin}: ${s.sections[id]}`}
                                onClick={() =>
                                  update({
                                    pinned_sections:
                                      me.prefs.pinned_sections.includes(
                                        id as Me["sections"][number],
                                      )
                                        ? me.prefs.pinned_sections.filter(
                                            (p) => p !== id,
                                          )
                                        : [
                                            ...me.prefs.pinned_sections,
                                            id as Me["sections"][number],
                                          ],
                                  })
                                }
                              >
                                <Pin size={12} />
                              </IconButton>
                            )}
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </nav>
            <div className="sidebar-bottom">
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
                  <Settings size={20} />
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
                    aria-label={
                      me.prefs.collapsed
                        ? s.profile
                        : `${me.name || me.available_roles[me.roles[0]] || s.profile}: ${s.profile}`
                    }
                  >
                    <Avatar name={me.name || s.profile} />
                    {!me.prefs.collapsed && (
                      <span>
                        <strong>{me.name || s.profile}</strong>
                        <small>
                          {me.available_roles[me.roles[0]] || s.profile}
                        </small>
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
              onClick={() => setMobile((value) => !value)}
            >
              <PanelLeftOpen size={18} />
            </IconButton>
            <button className="global-search" onClick={() => setCommand(true)}>
              <Search size={16} />
              <span>{s.search}</span>
              <kbd>Ctrl K</kbd>
            </button>
            <div className="grow" />
            <span className={`connection ${connection}`} role="status">
              {s[connection]}
            </span>
            <Button
              aria-label={`${s.queue}: ${health.data ? health.data.ai.queued + health.data.ai.running : s.noData}`}
              onClick={() => setQueue(true)}
            >
              <Layers size={16} />
              {health.data
                ? health.data.ai.queued + health.data.ai.running
                : s.noData}
            </Button>
            {canNotice && (
              <IconButton
                label={`${s.notifications}${summary.data ? `: ${summary.data.unread_count}` : ""}`}
                onClick={() => setNotifications(true)}
              >
                <Bell size={18} />
                {summary.data && summary.data.unread_count > 0 && (
                  <span>{summary.data.unread_count}</span>
                )}
              </IconButton>
            )}
            <Button
              aria-expanded={dock}
              aria-label={s.assistant}
              className="ai-toggle"
              onClick={() => setDock((value) => !value)}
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
          {!!me.prefs.open_tabs.length && (
            <nav className="object-tabs" aria-label={s.tabs}>
              {me.prefs.open_tabs.map((tab) => (
                <div
                  className={`object-tab ${objectPath(tab) === pathname ? "active" : ""}`}
                  key={`${tab.kind}:${tab.id}`}
                >
                  <button onClick={() => go(objectPath(tab))} title={tab.title}>
                    <Layers size={13} />
                    {tab.title}
                  </button>
                  <IconButton
                    label={`${s.closeTab}: ${tab.title}`}
                    onClick={() => {
                      const open_tabs = me.prefs.open_tabs.filter(
                        (t) => t.kind !== tab.kind || t.id !== tab.id,
                      );
                      update({ open_tabs });
                      if (objectPath(tab) === pathname)
                        go(
                          open_tabs.length
                            ? objectPath(open_tabs.at(-1)!)
                            : "/home",
                        );
                    }}
                  >
                    <X size={12} />
                  </IconButton>
                </div>
              ))}
            </nav>
          )}
          <div className="content-with-dock">
            <main id="content" tabIndex={-1}>
              {(!["products", "feedback", "factory", "editor"].includes(
                section,
              ) ||
                activeObject) && (
                <PageHeader
                  title={title}
                  subtitle=""
                  action={
                    activeObject && section === "tables" ? (
                      <IconButton
                        label={s.inspect}
                        onClick={() => setSelected({ ...activeObject, title })}
                      >
                        <PanelRightOpen size={18} />
                      </IconButton>
                    ) : activeObject && activeObject.kind !== "knowledge" ? (
                      <Button
                        onClick={() => setSelected({ ...activeObject, title })}
                      >
                        {s.inspect}
                      </Button>
                    ) : undefined
                  }
                />
              )}
              {!permitted ? (
                <EmptyState title={s.unavailable} reason={s.forbidden} />
              ) : section === "tables" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Tables
                    me={me}
                    id={activeObject?.id}
                    select={openObject}
                    go={go}
                  />
                </Suspense>
              ) : section === "reports" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Reports
                    me={me}
                    id={activeObject?.id}
                    select={openObject}
                    go={go}
                  />
                </Suspense>
              ) : section === "team" ? (
                <Suspense fallback={<Skeleton rows={5} />}><Team me={me} id={activeObject?.id} select={openObject} go={go} /></Suspense>
              ) : activeObject ? (
                <section className="panel">
                  <Suspense fallback={<Skeleton rows={5} />}>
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
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Day me={me} select={openObject} go={go} />
                </Suspense>
              ) : section === "tasks" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Tasks
                    me={me}
                    update={update}
                    select={openObject}
                    inspect={setSelected}
                    create={() => setCreate(true)}
                  />
                </Suspense>
              ) : section === "sales" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Sales me={me} update={update} select={openObject} />
                </Suspense>
              ) : section === "feedback" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Feedback me={me} update={update} />
                </Suspense>
              ) : section === "editor" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Editor me={me} />
                </Suspense>
              ) : section === "products" ? (
                <Products me={me} select={openObject} inspect={setSelected} />
              ) : section === "factory" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Factory me={me} />
                </Suspense>
              ) : section === "finance" ? (
                <Finance me={me} />
              ) : ["products", "tasks", "tables", "reports"].includes(
                  section,
                ) ? (
                <Registry
                  section={
                    section as "products" | "tasks" | "tables" | "reports"
                  }
                  select={openObject}
                  inspect={setSelected}
                />
              ) : section === "supply" ? (
                <Suspense fallback={<Skeleton rows={5} />}>
                  <Supply me={me} select={openObject} />
                </Suspense>
              ) : section === "new-products" ? (
                <Suspense fallback={<Skeleton rows={5} />}><NewProducts me={me} go={go} /></Suspense>
              ) : section === "settings" ? (
                <Suspense fallback={<Skeleton rows={5} />}><SettingsScreen me={me} profile={pref} openAutopilot={() => go("/autopilot")} /></Suspense>
              ) : section === "autopilot" ? (
                <Suspense fallback={<Skeleton rows={5} />}><Autopilot me={me} select={openObject} /></Suspense>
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
            </main>
            {dock && (
              <aside className="ai-dock" aria-label={s.assistant}>
                <div className="row-between">
                  <h2>{s.assistant}</h2>
                  <IconButton label={s.close} onClick={() => setDock(false)}>
                    <X size={18} />
                  </IconButton>
                </div>
                <p className="muted">
                  {s.context}: {title}
                </p>
                <p>{s.assistantHint}</p>
                <p>{health.data?.ai.reason || s.assistantPending}</p>
                <Button onClick={() => setQueue(true)}>{s.queue}</Button>
              </aside>
            )}
          </div>
        </div>
      </div>
      {command && (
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
      )}
      <Inspector
        open={!!selected}
        onOpenChange={(value) => {
          if (!value) setSelected(null);
        }}
        title={selected?.title || s.inspect}
      >
        {selected && (
          <>
            <Suspense fallback={<Skeleton rows={5} />}>
              {selected.kind === "task" ? (
                <TaskDetails
                  key={selected.id}
                  id={selected.id}
                  select={openObject}
                />
              ) : (
                <Details item={selected} />
              )}
            </Suspense>
            <Button onClick={() => openObject(selected)}>{s.open}</Button>
          </>
        )}
      </Inspector>
      <Dialog
        open={notifications}
        onOpenChange={setNotifications}
        title={s.notifications}
        description={s.newNotification}
      >
        <QueryState
          pending={inbox.isPending}
          error={inbox.error}
          retry={() => void inbox.refetch()}
        />
        {inbox.data?.items.length === 0 && <p>{s.noNotifications}</p>}
        <ul className="live-list">
          {inbox.data?.items.map((item) => (
            <li key={item.id}>
              <div>
                <strong>{item.title}</strong>
                <small>{date(item.last_event_at)}</small>
              </div>
              <Button
                onClick={() => {
                  void result(
                    api.POST("/notifications/inbox/read", {
                      body: {
                        items: [
                          { id: item.id, seen_event_count: item.event_count },
                        ],
                      },
                    }),
                  )
                    .then(() =>
                      client.invalidateQueries({
                        queryKey: ["platform", "notifications"],
                      }),
                    )
                    .catch(() => toast.error(s.failed));
                }}
              >
                {s.read}
              </Button>
            </li>
          ))}
        </ul>
        <Button
          disabled={
            noticePermission === "denied" ||
            noticePermission === "unsupported" ||
            noticePermission === "granted"
          }
          onClick={() => {
            void Notification.requestPermission().then(setNoticePermission);
          }}
        >
          {noticePermission === "denied"
            ? s.deniedNotifications
            : noticePermission === "unsupported"
              ? s.unsupportedNotifications
              : s.allowNotifications}
        </Button>
      </Dialog>
      <Dialog
        open={queue}
        onOpenChange={setQueue}
        title={s.queue}
        description={health.data?.ai.reason || s.assistantHint}
      >
        <p>
          {s.jobs}: {health.data?.ai.queued ?? s.noData} · {s.running}:{" "}
          {health.data?.ai.running ?? s.noData}
        </p>
        {canNotice && (
          <QueryState
            pending={ai.isPending}
            error={ai.error}
            retry={() => void ai.refetch()}
          />
        )}
        <ul className="live-list">
          {ai.data?.queue.map((job) => (
            <li key={String(job.id)}>
              <span>
                {s.aiTasks[job.task_code as keyof typeof s.aiTasks] || s.aiTask}
              </span>
              <span>
                {s.statuses[job.status as keyof typeof s.statuses] ||
                  String(job.status)}
              </span>
            </li>
          ))}
        </ul>
      </Dialog>
      <CreateTask
        open={create}
        close={() => setCreate(false)}
        me={me}
        created={(item) => {
          setCreate(false);
          openObject(item);
        }}
      />
    </>
  );
}

function CreateTask({
  open,
  close,
  me,
  created,
}: {
  open: boolean;
  close: () => void;
  me: Me;
  created: (item: SearchItem) => void;
}) {
  const [due, setDue] = useState("");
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
            due_on: String(fields.get("due_on")),
            role: me.roles[0],
            priority: "normal",
          },
        }),
      );
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      void client.invalidateQueries({ queryKey: ["platform", "myday"] });
      toast.success(s.taskCreated);
      created({ kind: "task", id: task.id, title: task.title });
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
          label={s.taskTitle}
          required
          minLength={3}
          maxLength={200}
        />
        <PeriodPicker
          mode="date"
          name="due_on"
          label={s.due}
          required
          value={due}
          onChange={setDue}
        />
        {error && <p role="alert">{error}</p>}
        <Button type="submit" variant="primary" disabled={pending}>
          {s.create}
        </Button>
      </form>
    </Dialog>
  );
}
