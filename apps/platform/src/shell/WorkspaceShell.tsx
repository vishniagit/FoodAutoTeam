import { DisplayProvider } from "../sections/settings/display-model";
import { adSearchCopy } from "../sections/ads-search/copy";
import { SectionPurpose } from "../experience/SectionPurpose";
import { NavIcon } from "../ui/NavIcon";
import { v6 } from "../i18n/v6";
import { panelWidth } from "./nav-prefs";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { SlowRequest, SectionRequestNotice } from "./SlowRequest";
import { ObjectTabs } from "../ui/ObjectTabs";
import { ScreenCache } from "../experience/ScreenCache";
import { ExperienceProvider } from "../experience/context";
import { Breadcrumbs, ScrollMemory } from "../experience/Navigation";
import { SectionHelp } from "../help/Help";
import { p23 } from "../i18n/p23";
import { Suspense } from "react";
import { Search, Sparkles, PanelLeftOpen, PanelRightOpen, Layers, Pin, Ellipsis, Palette } from "lucide-react";
import { shell as s } from "../i18n/shell";
import { AccentOptions, accentPaletteTitle, Button, IconButton, PageHeader, Skeleton } from "../ui/primitives";
import { Dialog, Inspector, Popover } from "../ui/overlays";
import { JobQueuePanel } from "./JobQueue";
import { jobCopy } from "./jobs-model";
import { SkipLink } from "./SkipLink";
import { Details } from "./Screens";
import { objectPath, type Me } from "./model";
import Notifications from "./Notifications";
import Assistant from "./Assistant";
import { PanelPreferences, SidePanel } from "../ui/SidePanel";
import { mobileCopy as m } from "../i18n/mobile";
import { Commands, TaskInspector } from "./WorkspaceRoutes";
import { useWorkspaceShell } from "./useWorkspaceShell";
import { renderSidebar } from "./WorkspaceSidebar";
import { renderSection } from "./WorkspaceSections";
import { CreateTask } from "./CreateTask";

export function Workspace({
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
  const view = useWorkspaceShell({ me, pathname, go, onLogout });
  const {
    update, address, connection, command, setCommand, dock, setDock, notifications,
    setNotifications, queue, setQueue, mobile, setMobile, create, setCreate, insightTask,
    setInsightTask, selected, setSelected, install, setInstall, sections, navigation, pins,
    togglePin, section, permitted, activeObject, title, tabPath, openObject, dismiss,
    canNotice, jobs, pref,
  } = view;
  const params = new URL(address, location.origin).searchParams;
  const reportPurpose = activeObject || params.has("chart") || params.get("tab") === "builder"
    ? "input" : "report";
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
          {renderSidebar(view)}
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
              <div className="workspace-tools">
                <span className="connection workspace-connection" data-connection={connection}
                  role="status" title={s[connection]}>
                  <span className="workspace-connection-dot" aria-hidden="true" />
                  <span className="workspace-connection-label">{s[connection]}</span>
                </span>
                <Popover title={accentPaletteTitle} contentClassName="workspace-palette-popover"
                  trigger={
                    <Button variant="ghost" size="icon" className="workspace-palette-trigger"
                      aria-label={accentPaletteTitle} title={accentPaletteTitle}>
                      <Palette size={18} aria-hidden="true" />
                    </Button>
                  }>
                  <AccentOptions value={me.prefs.accent} onChange={(accent) => update({ accent })} />
                </Popover>
                <Button
                  className="workspace-queue"
                  aria-expanded={queue}
                  aria-label={jobs.data ? jobCopy.badge(jobs.data.active) : `${s.queue}: ${s.noData}`}
                  title={s.queue}
                  onClick={() => setQueue(true)}
                >
                  <Layers size={18} aria-hidden="true" />
                  <span className="workspace-count">{jobs.data ? jobs.data.active : s.noData}</span>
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
                  variant="primary"
                  aria-expanded={dock}
                  aria-label={s.assistant}
                  className="ai-toggle workspace-assistant"
                  onClick={() => {
                    setDock((value) => !value);
                    setNotifications(false);
                  }}
                >
                  <Sparkles size={18} aria-hidden="true" />
                  <span className="workspace-assistant-label">{s.assistant}</span>
                </Button>
              </div>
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
                        (activeObject && activeObject.kind !== "product")) &&
                        !(permitted && ["finance", "supply", "team"].includes(section)) && (
                        <PageHeader
                          title={title}
                          subtitle=""
                          action={
                            <>
                              {permitted && section === "reports" && <SectionPurpose purpose={reportPurpose} />}
                            {activeObject && section === "tables" ? (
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
                            ) : permitted && section === "sales" &&
                              !["prices", "ads"].includes(params.get("tab") ?? "") ? (
                              <SectionPurpose purpose="report" />
                            ) : undefined}
                            </>
                          }
                        />
                      )}
                      {renderSection(view)}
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
                <NavIcon appearance="outline" id={id} />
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
            {navigation.map(({ id: groupId, items }) => {
              const visible = items.filter((id) => sections.includes(id));
              return visible.length > 0 && (
                <div className="live-nav-group" key={groupId}>
                  <p className="live-nav-group-label">{s.navigationGroups[groupId]}</p>
                  {visible.map((id) => (
                    <div className="mobile-nav-row" key={id}>
                      <Button
                        className={`nav-item ${section === id && !view.seoSelected ? "active" : ""}`}
                        aria-current={section === id && !view.seoSelected ? "page" : undefined}
                        onClick={() => {
                          go(`/${id}`);
                          setMobile(false);
                        }}
                      >
                        <NavIcon appearance="outline" id={id} />
                        {s.sections[id]}
                      </Button>
                      {id === "insights" && me.permissions.includes("sales.read") && (
                        <Button className={`nav-item ${view.seoSelected ? "active" : ""}`}
                          aria-current={view.seoSelected ? "page" : undefined}
                          onClick={() => { go("/insights?tab=seo"); setMobile(false); }}>
                          <NavIcon id="seo" appearance="outline" />
                          {adSearchCopy.seo}
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              );
            })}
            <Button
              className="nav-item"
              onClick={() => {
                go("/help");
                setMobile(false);
              }}
            >
              <NavIcon appearance="outline" id="help" />
              {p23.help}
            </Button>
            {sections.includes("settings") && (
              <Button className={`nav-item ${section === "settings" ? "active" : ""}`}
                aria-current={section === "settings" ? "page" : undefined}
                onClick={() => { go("/settings"); setMobile(false); }}>
                <NavIcon appearance="outline" id="settings" />
                {s.sections.settings}
              </Button>
            )}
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
