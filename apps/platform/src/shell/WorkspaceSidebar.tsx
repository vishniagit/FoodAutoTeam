import { NavIcon } from "../ui/NavIcon";
import { v6 } from "../i18n/v6";
import { p23 } from "../i18n/p23";
import { adSearchCopy } from "../sections/ads-search/copy";
import { Fragment } from "react";
import { Link } from "@tanstack/react-router";
import { Search, ChevronsLeft, ChevronsRight, Bookmark, ChevronDown } from "lucide-react";
import { shell as s } from "../i18n/shell";
import { Button, IconButton, Avatar } from "../ui/primitives";
import { Popover } from "../ui/overlays";
import { type Section } from "./WorkspaceRoutes";
import { useWorkspaceShell } from "./useWorkspaceShell";

export function renderSidebar({
  me,
  pathname,
  go,
  update,
  setCommand,
  setMobile,
  sections,
  navigation,
  pins,
  foldedGroups,
  togglePin,
  section,
  seoSelected,
  pref,
}: Pick<ReturnType<typeof useWorkspaceShell>,
  "me" | "pathname" | "go" | "update" | "setCommand" | "setMobile" | "sections" | "navigation" | "pins" | "foldedGroups" | "togglePin" | "section" | "seoSelected" | "pref"
>) {
  return (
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
                      <NavIcon appearance="outline"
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
                        className="nav-pin"
                        aria-pressed={true}
                        onClick={() => togglePin(pin)}
                      >
                        <Bookmark size={16} aria-hidden="true" />
                      </IconButton>
                    )}
                  </div>
                ))}
            </div>
          )}
          {navigation.map(({ id: groupId, items }) => {
            const visible = items.filter((id) => sections.includes(id));
            if (!visible.length) return null;
            const folded = foldedGroups.includes(groupId);
            return (
              <div className="live-nav-group" key={groupId}>
                {!me.prefs.collapsed && (
                  <button
                    className="live-nav-group-label nav-group-toggle"
                    aria-expanded={!folded}
                    onClick={() =>
                      update({
                        nav_groups: folded
                          ? foldedGroups.filter(
                              (g) => g !== groupId,
                            )
                          : [...foldedGroups, groupId],
                      })
                    }
                  >
                    {s.navigationGroups[groupId]}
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
                        <NavIcon appearance="outline"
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
                          className="nav-pin"
                          aria-pressed={pins.some((p) => p.id === id)}
                          onClick={() =>
                            togglePin({
                              id,
                              section: id,
                              title: s.sections[id],
                              path: `/${id}`,
                            })
                          }
                        >
                          <Bookmark size={16} aria-hidden="true" />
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
                          <NavIcon id="seo" appearance="outline" size={me.prefs.collapsed ? 24 : 20} />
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
            <NavIcon appearance="outline" id="help" size={me.prefs.collapsed ? 24 : 20} />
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
              <NavIcon appearance="outline"
                id="settings"
                size={me.prefs.collapsed ? 24 : 20}
              />
              {!me.prefs.collapsed && <span>{s.sections.settings}</span>}
            </Link>
          )}
          <Button
            variant="ghost"
            className="nav-collapse"
            aria-label={me.prefs.collapsed ? s.expand : s.collapse}
            aria-expanded={!me.prefs.collapsed}
            title={me.prefs.collapsed ? s.expand : s.collapse}
            onClick={() => update({ collapsed: !me.prefs.collapsed })}
          >
            {me.prefs.collapsed ? (
              <ChevronsRight size={18} aria-hidden="true" />
            ) : (
              <ChevronsLeft size={18} aria-hidden="true" />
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
  );
}
