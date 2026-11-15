import { c } from "./i18n/real";
import { copy2 } from "./i18n/iteration2";
import { copy3 } from "./i18n/iteration3";
import {
  AccentPicker,
  DensityPicker,
  DirectionPicker,
} from "./ui/Personalization";
import { msg, fmt } from "./i18n/ru";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Link,
  Outlet,
  useNavigate,
  useRouterState,
} from "@tanstack/react-router";
import { motion, MotionConfig } from "motion/react";
import { Toaster } from "sonner";
import {
  House,
  Package,
  CheckSquare,
  BarChart3,
  Wallet,
  Sparkles,
  PanelLeftClose,
  PanelLeftOpen,
  Moon,
  Sun,
  Search,
  X,
  Layers,
  Bell,
  Keyboard,
  ArrowUpRight,
  Send,
  WandSparkles,
  Image,
  Table2,
  FileChartColumn,
} from "lucide-react";
import {
  data,
  screens,
  roles,
  copy,
  type Product,
  type Task,
  type ScreenId,
} from "./lab/content";
import { Context } from "./lab/context";
import {
  readPreferences,
  savePreferences,
  type Preferences,
} from "./lib/preferences";
import {
  Button,
  IconButton,
  Avatar,
  Badge,
  Select,
  Money,
  Metric,
  ProductThumb,
  MarketplaceTag,
  PageHeader,
  Input,
  Switch,
} from "./ui/primitives";
import { CommandPalette, Dialog, Inspector, Popover } from "./ui/overlays";
import type { CommandItem } from "./ui/overlays";

const icons = {
  day: House,
  products: Package,
  product: Package,
  factory: WandSparkles,
  editor: Image,
  sales: BarChart3,
  reports: FileChartColumn,
  tables: Table2,
  pnl: Wallet,
  tasks: CheckSquare,
};
type ObjectTab = {
  id: string;
  title: string;
  screen: ScreenId;
  productId?: string;
};
export default function App() {
  const [prefs, setPrefs] = useState(readPreferences);
  const [command, setCommand] = useState(false);
  const [help, setHelp] = useState(false);
  const [queue, setQueue] = useState(false);
  const [dock, setDock] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [selected, setSelected] = useState<Product | Task | null>(null);
  const [productId, setProductId] = useState(data.products[0].id);
  const [tabs, setTabs] = useState<ObjectTab[]>([]);
  const [message, setMessage] = useState("");
  const [answer, setAnswer] = useState("");
  const route = useNavigate();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const current = screens.find((s) => pathname === `/lab/screens/${s.id}`);
  const gAt = useRef(0);
  function navigate(screen: ScreenId) {
    void route({ to: "/lab/screens/$screenId", params: { screenId: screen } });
    setMobileNav(false);
  }
  function openProduct(p: Product) {
    // Snapshot only the chosen photo, rather than all catalog thumbnails.
    document
      .querySelectorAll<HTMLElement>("[data-product-transition]")
      .forEach((photo) => {
        photo.style.viewTransitionName =
          photo.dataset.productTransition === p.id ? `product-${p.id}` : "none";
      });
    setProductId(p.id);
    setTabs((prev) =>
      prev.some((t) => t.id === p.id)
        ? prev
        : [
            ...prev,
            { id: p.id, title: p.name, screen: "product", productId: p.id },
          ],
    );
    setSelected(null);
    navigate("product");
  }
  function preference(patch: Partial<Preferences>) {
    setPrefs((p) => ({ ...p, ...patch }));
    const url = new URL(location.href);
    for (const key of ["accent", "density", "direction"] as const)
      if (patch[key]) url.searchParams.set(key, patch[key]);
    history.replaceState(null, "", url);
  }
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = prefs.theme;
    document.documentElement.dataset.direction = prefs.direction;
    document.documentElement.dataset.density = prefs.density;
    document.documentElement.dataset.accent = prefs.accent;
    document.documentElement.dataset.patterns = String(prefs.chartPatterns);
    savePreferences(prefs);
  }, [prefs]);
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      const input =
        event.target instanceof HTMLElement &&
        (event.target.matches(
          'input, textarea, select, [contenteditable="true"]',
        ) ||
          event.target.closest('[role="dialog"], [role="listbox"]'));
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommand((v) => !v);
        return;
      }
      if (input || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "?") {
        setHelp(true);
        return;
      }
      if (event.key === "Escape") {
        setDock(false);
        setMobileNav(false);
      }
      if (event.key === "g") {
        gAt.current = Date.now();
        return;
      }
      if (Date.now() - gAt.current < 1000) {
        const s = screens.find((s) => s.key === event.key);
        if (s) {
          event.preventDefault();
          void route({
            to: "/lab/screens/$screenId",
            params: { screenId: s.id },
          });
        }
        gAt.current = 0;
      }
      if (event.key === "e" && pathname === "/lab/screens/product")
        void route({
          to: "/lab/screens/$screenId",
          params: { screenId: "editor" },
        });
    };
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  }, [route, pathname]);
  const commands = useMemo<CommandItem[]>(
    () => [
      ...screens.map((s) => ({
        id: `screen-${s.id}`,
        label: s.title,
        group: msg("razdely"),
        shortcut: s.key ? `G ${s.key.toUpperCase()}` : undefined,
        action: () =>
          void route({
            to: "/lab/screens/$screenId",
            params: { screenId: s.id },
          }),
      })),
      ...data.products.map((p) => ({
        id: p.id,
        label: `${p.name} · ${p.code}`,
        group: msg("tovary"),
        action: () => {
          setProductId(p.id);
          setTabs((prev) =>
            prev.some((t) => t.id === p.id)
              ? prev
              : [
                  ...prev,
                  {
                    id: p.id,
                    title: p.name,
                    screen: "product",
                    productId: p.id,
                  },
                ],
          );
          void route({
            to: "/lab/screens/$screenId",
            params: { screenId: "product" },
          });
        },
      })),
      ...data.tasks.map((t) => ({
        id: t.id,
        label: t.title,
        group: msg("zadachi"),
        action: () => setSelected(t),
      })),
      {
        id: "saved-report",
        label: msg("prodazhi_po_ploschadkam"),
        group: msg("otchety"),
        action: () =>
          void route({
            to: "/lab/screens/$screenId",
            params: { screenId: "reports" },
          }),
      },
      {
        id: "theme",
        label: msg("pereklyuchit_temu"),
        group: msg("komandy"),
        action: () =>
          setPrefs((p) => ({
            ...p,
            theme: p.theme === "light" ? "dark" : "light",
          })),
      },
    ],
    [route],
  );
  const title =
    current?.id === "product"
      ? (data.products.find((p) => p.id === productId)?.name ?? current.title)
      : (current?.title ?? copy.lab);
  function closeTab(tab: ObjectTab) {
    const remaining = tabs.filter((t) => t.id !== tab.id);
    setTabs(remaining);
    if (
      current?.id === tab.screen &&
      (tab.screen !== "product" || tab.productId === productId)
    ) {
      const next = remaining.at(-1);
      if (next) {
        if (next.productId) setProductId(next.productId);
        navigate(next.screen);
      } else navigate("day");
    }
  }
  return (
    <MotionConfig reducedMotion="user">
      <Context.Provider
        value={{
          role: prefs.role,
          theme: prefs.theme,
          accent: prefs.accent,
          density: prefs.density,
          direction: prefs.direction,
          chartPatterns: prefs.chartPatterns,
          preference,
          productId,
          navigate,
          openProduct,
          inspect: setSelected,
        }}
      >
        <a className="skip-link" href="#content">
          {msg("k_soderzhimomu")}
        </a>
        <div
          className={`app-shell ${prefs.collapsed ? "collapsed" : ""} ${mobileNav ? "mobile-nav-open" : ""}`}
        >
          <aside className="sidebar">
            <div className="sidebar-inner">
              <div className="brand">
                <span className="brand-symbol">
                  s<span>·</span>
                </span>
                {!prefs.collapsed && (
                  <>
                    <strong>slimteam</strong>
                  </>
                )}
              </div>
              <nav aria-label={msg("razdely_platformy")}>
                {[
                  msg("rabochee_mesto"),
                  msg("katalog"),
                  msg("kontent"),
                  msg("analitika"),
                ].map((group) => (
                  <div className="nav-group" key={group}>
                    {!prefs.collapsed && (
                      <span className="nav-label">{group}</span>
                    )}
                    {screens
                      .filter((s) => s.section === group && s.id !== "product")
                      .map((s) => {
                        const Icon = icons[s.id];
                        return (
                          <Link
                            key={s.id}
                            to="/lab/screens/$screenId"
                            params={{ screenId: s.id }}
                            className={
                              current?.id === s.id
                                ? "nav-item active"
                                : "nav-item"
                            }
                            aria-label={prefs.collapsed ? s.title : undefined}
                            title={prefs.collapsed ? s.title : undefined}
                            aria-current={
                              current?.id === s.id ? "page" : undefined
                            }
                          >
                            <Icon size={18} />
                            {!prefs.collapsed && (
                              <>
                                <span>{s.title}</span>
                                {s.id === "tasks" && (
                                  <small>{data.tasks.length}</small>
                                )}
                              </>
                            )}
                          </Link>
                        );
                      })}
                  </div>
                ))}
              </nav>
              <div className="sidebar-bottom">
                <button
                  className="nav-item"
                  onClick={() => setHelp(true)}
                  aria-label={msg("goryachie_klavishi")}
                >
                  <Keyboard size={18} />
                  {!prefs.collapsed && (
                    <>
                      <span>{msg("goryachie_klavishi")}</span>
                      <kbd>?</kbd>
                    </>
                  )}
                </button>
                <button
                  className="nav-item collapse-control"
                  onClick={() =>
                    setPrefs((p) => ({ ...p, collapsed: !p.collapsed }))
                  }
                  aria-label={
                    prefs.collapsed
                      ? msg("razvernut_menyu")
                      : msg("svernut_menyu")
                  }
                >
                  {prefs.collapsed ? (
                    <PanelLeftOpen size={18} />
                  ) : (
                    <PanelLeftClose size={18} />
                  )}{" "}
                  {!prefs.collapsed && <span>{msg("svernut_menyu")}</span>}
                </button>
                <Popover
                  title={copy3.profile}
                  trigger={
                    <button
                      type="button"
                      className="sidebar-profile"
                      title={copy3.profile}
                    >
                      <Avatar name={msg("komanda_slimteam")} initials="ST" />
                      {!prefs.collapsed && (
                        <div>
                          <strong>{msg("komanda_slimteam")}</strong>
                          <small>{copy2.s001}</small>
                        </div>
                      )}
                      <span className="sr-only">{copy3.profile}</span>
                    </button>
                  }
                >
                  <div className="profile-settings">
                    <AccentPicker />
                    <div>
                      <strong>{copy3.density}</strong>
                      <DensityPicker />
                    </div>
                    <div>
                      <strong>{copy3.accessibility}</strong>
                      <Switch
                        label={copy3.patterns}
                        checked={prefs.chartPatterns}
                        onChange={(chartPatterns) =>
                          preference({ chartPatterns })
                        }
                      />
                    </div>
                    <p className="small muted">{copy3.accentHint}</p>
                  </div>
                </Popover>
              </div>
            </div>
          </aside>
          <div className="main-shell">
            <header className="topbar">
              <IconButton
                label={msg("otkryt_menyu")}
                className="mobile-menu"
                onClick={() => setMobileNav((v) => !v)}
              >
                <PanelLeftOpen size={18} />
              </IconButton>
              <button
                className="global-search"

                onClick={() => setCommand(true)}
              >
                <Search size={16} />
                <span>{copy.search}</span>
                <kbd>Ctrl K</kbd>
              </button>
              <div className="grow" />
              <DirectionPicker />
              <Select
                label={msg("rabochaya_rol")}
                value={prefs.role}
                onChange={(role) => setPrefs((p) => ({ ...p, role }))}
                options={roles}
              />
              <DensityPicker />
              <IconButton
                label={
                  prefs.theme === "light"
                    ? msg("temnaya_tema")
                    : msg("svetlaya_tema")
                }
                onClick={() =>
                  setPrefs((p) => ({
                    ...p,
                    theme: p.theme === "light" ? "dark" : "light",
                  }))
                }
              >
                {prefs.theme === "light" ? (
                  <Moon size={18} />
                ) : (
                  <Sun size={18} />
                )}
              </IconButton>
              <IconButton
                label={msg("ochered_i_uvedomleniya")}
                onClick={() => setQueue(true)}
              >
                <Bell size={18} />
              </IconButton>
              <Button
                className={`ai-toggle ${dock ? "selected" : ""}`}
                icon={<Sparkles size={16} />}
                onClick={() => setDock((v) => !v)}
                aria-expanded={dock}
              >
                {msg("assistent")}
              </Button>
            </header>
            {tabs.length > 0 && (
              <div className="object-tabs" aria-label={msg("otkrytye_obekty")}>
                {tabs.map((tab) => (
                  <div
                    className={`object-tab ${current?.id === tab.screen && (tab.screen !== "product" || tab.productId === productId) ? "active" : ""}`}
                    key={tab.id}
                  >
                    <button
                      onClick={() => {
                        if (tab.productId) setProductId(tab.productId);
                        navigate(tab.screen);
                      }}
                    >
                      <Layers size={13} />
                      {tab.title}
                    </button>
                    <IconButton
                      label={fmt("zakryt_vkladku_0", tab.title)}
                      onClick={() => closeTab(tab)}
                    >
                      <X size={12} />
                    </IconButton>
                  </div>
                ))}
              </div>
            )}
            <div className="content-with-dock">
              <main id="content" tabIndex={-1}>
                <PageHeader
                  title={title}
                  subtitle={
                    current?.subtitle ??
                    msg("tokeny_komponenty_i_rabochie_scenarii_novoi_platformy")
                  }
                />
                <motion.div
                  className="route-frame"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: 0.12 }}
                >
                  <Outlet />
                </motion.div>
              </main>
              {dock && (
                <motion.aside
                  initial={{ x: 320, opacity: 0 }}
                  animate={{ x: 0, opacity: 1 }}
                  transition={{ type: "spring", stiffness: 420, damping: 42 }}
                  className="ai-dock"
                  aria-label={msg("ii_assistent")}
                >
                  <div className="row-between">
                    <h2>
                      <Sparkles size={18} /> {msg("assistent_2")}
                    </h2>
                    <IconButton
                      label={msg("zakryt_assistenta")}
                      onClick={() => setDock(false)}
                    >
                      <X size={16} />
                    </IconButton>
                  </div>
                  <p className="muted">
                    {msg("kontekst")}
                    {title}
                    {selected
                      ? ` · ${"name" in selected ? selected.name : selected.title}`
                      : ""}
                  </p>
                  <div className="assistant-message">
                    {msg(
                      "pomogu_razobratsya_s_tekuschim_ekranom_kakie_dannye_vy_h",
                    )}
                  </div>
                  {answer && (
                    <div role="status" className="assistant-message">
                      {answer}
                    </div>
                  )}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      setAnswer(
                        fmt(
                          "zapros_0_otnositsya_k_ekranu_1_v_p1_pokazan_maket_otveta",
                          message,
                          title,
                        ),
                      );
                      setMessage("");
                    }}
                  >
                    <Input
                      label={msg("soobschenie_assistentu")}
                      value={message}
                      onChange={(e) => setMessage(e.target.value)}
                      placeholder={msg("chto_nuzhno_sdelat")}
                    />
                    <Button
                      type="submit"
                      disabled={!message.trim()}
                      icon={<Send size={14} />}
                    >
                      {msg("otpravit_v_makete")}
                    </Button>
                  </form>
                </motion.aside>
              )}
            </div>
          </div>
        </div>
        <CommandPalette
          open={command}
          onOpenChange={setCommand}
          items={commands}
        />
        <Dialog
          open={help}
          onOpenChange={setHelp}
          title={msg("goryachie_klavishi")}
          description={msg("komandy_ne_srabatyvayut_vo_vremya_vvoda_teksta")}
        >
          <dl className="shortcut-list">
            {[
              ["Ctrl / ⌘ + K", msg("poisk_tovarov_zadach_otchetov_i_komand")],
              ["G → H / P / T", msg("moi_den_tovary_zadachi")],
              ["G → F / E", msg("fabrika_redaktor")],
              ["G → S / R / A / M", msg("prodazhi_otchety_tablicy_p_l")],
              ["J / K", msg("sleduyuschaya_predyduschaya_stroka_spiska")],
              ["Enter", msg("otkryt_stroku")],
              ["E", msg("redaktor_iz_kartochki_tovara")],
              ["Esc", msg("zakryt_dialog_ili_panel")],
              ["?", msg("eta_spravka")],
            ].map(([key, value]) => (
              <div key={key}>
                <dt>
                  <kbd>{key}</kbd>
                </dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </Dialog>
        <Dialog
          open={queue}
          onOpenChange={setQueue}
          title={msg("ochered_i_uvedomleniya")}
          description={c.taskSnapshot}
        >
          <div className="stack">
            {data.tasks
              .filter((t) => t.bucket === "overdue")
              .slice(0, 6)
              .map((t) => (
                <button
                  className="task-line"
                  key={t.id}
                  onClick={() => {
                    setQueue(false);
                    setSelected(t);
                  }}
                >
                  <span className="grow">
                    <strong>{t.title}</strong>
                    <small>{t.owner}</small>
                  </span>
                  <Badge tone="danger">
                    {t.overdueDays}
                    {copy2.s005}
                  </Badge>
                </button>
              ))}
          </div>
        </Dialog>
        <Inspector
          open={selected !== null}
          onOpenChange={(open) => {
            if (!open) setSelected(null);
          }}
          title={
            selected
              ? "name" in selected
                ? selected.name
                : selected.title
              : msg("detali")
          }
        >
          {selected &&
            ("code" in selected ? (
              <div className="stack">
                <ProductThumb
                  name={selected.name}
                  photo={selected.photo}
                  large
                />
                <div className="inline">
                  {selected.marketplaces.map((m) => (
                    <MarketplaceTag market={m} key={m} />
                  ))}
                </div>
                <Metric label={msg("artikul")} value={selected.code} />
                <Metric
                  label={c.average}
                  value={<Money value={selected.price} />}
                />
                <Metric
                  label={msg("sebestoimost")}
                  value={
                    <Money
                      value={selected.cost}
                      reason={msg("net_dannyh_v_makete")}
                    />
                  }
                />
                <Button variant="primary" onClick={() => openProduct(selected)}>
                  {msg("otkryt_kartochku")}
                  <ArrowUpRight size={16} />
                </Button>
              </div>
            ) : (
              <div className="stack">
                <Badge tone="info">{selected.status}</Badge>
                <Metric label={msg("otvetstvennyi")} value={selected.owner} />
                <Metric
                  label={msg("srok")}
                  value={selected.due ?? copy2.s006}
                />
                <Metric label={msg("prioritet")} value={selected.priority} />
                <Button
                  onClick={() => {
                    setSelected(null);
                    navigate("tasks");
                  }}
                >
                  {msg("otkryt_zadachi")}
                </Button>
              </div>
            ))}
        </Inspector>
        <Toaster
          theme={prefs.theme}
          richColors
          position="bottom-right"
          closeButton
          containerAriaLabel={msg("uvedomleniya")}
          toastOptions={{
            className: "slim-toast",
            closeButtonAriaLabel: msg("zakryt_uvedomlenie"),
          }}
        />
      </Context.Provider>
    </MotionConfig>
  );
}
