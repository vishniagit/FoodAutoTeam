import { BlockMenu } from "../ui/BlockMenu";
import { BlockScope, type BlockEvidence } from "../ui/BlockMenu-model";
import { catalogBlock, layoutBlockDescription } from "./block-catalog";
import {
  Children,
  Fragment,
  isValidElement,
  useState,
  useContext,
  useId,
  useEffect,
  useLayoutEffect,
  useRef,
  type CSSProperties,
  Suspense,
  cloneElement,
  type ReactElement,
  type ReactNode,
  type HTMLAttributes,
  type ComponentPropsWithRef,
} from "react";
import {
  GripVertical,
  ChevronUp,
  ChevronDown,
  EyeOff,
  SlidersHorizontal,
} from "lucide-react";
import { createPortal } from "react-dom";
import { Button, Card, Checkbox, IconButton, Select } from "../ui/primitives";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "./context";
import {
  blockDefaults,
  moveBlock,
  packRows,
  reconcileBlocks,
  TABLET_SPAN,
  WIDTH_SPAN,
  type BlockPrefs,
} from "./model";
import {
  BlockEmbedded,
  BlockProjection,
  LayoutPage,
  ProjectionTitle,
  useBlockProjection,
} from "./block-context";
import {
  blockText,
  defaultTabs,
  migrateLayouts,
  type PinnedBlock,
} from "./blocks";
import { useScreenAddress } from "./address";
type Block = {
  id: string;
  title: string;
  children: ReactNode;
  defaultWidth?: BlockPrefs["width"];
  evidence?: BlockEvidence;
  href?: string;
  source?: PinnedBlock;
};
export function ScreenBlock({ children, id, title }: Block) {
  return (
    <BlockMenu title={title}>
      <div data-screen-block={id}>{children}</div>
    </BlockMenu>
  );
}
function ProjectedContent({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const announceTitle = useContext(ProjectionTitle);
  useEffect(() => {
    announceTitle?.(title);
  }, [title, announceTitle]);
  return (
    <BlockProjection.Provider value={null}>
      <BlockEmbedded.Provider value={true}>
        <div data-pinned-content>{children}</div>
      </BlockEmbedded.Provider>
    </BlockProjection.Provider>
  );
}
function containsBlock(children: ReactNode): boolean {
  return Children.toArray(children).some(
    (child) =>
      isValidElement<{ children?: ReactNode }>(child) &&
      (child.type === ScreenBlock ||
        ((child.type === Fragment ||
          child.type === Suspense ||
          typeof child.type === "string") &&
          containsBlock(child.props.children))),
  );
}
function flatten(children: ReactNode): ReactNode[] {
  return Children.toArray(children).flatMap<ReactNode>((child) =>
    isValidElement<{ children?: ReactNode }>(child) && child.type === Fragment
      ? flatten(child.props.children)
      : isValidElement<{ children?: ReactNode; fallback?: ReactNode }>(child) &&
          child.type === Suspense &&
          containsBlock(child.props.children)
        ? flatten(child.props.children).map((node) =>
            isValidElement<Block>(node) && node.type === ScreenBlock ? (
              cloneElement(node, {
                children: (
                  <Suspense fallback={child.props.fallback}>
                    {node.props.children}
                  </Suspense>
                ),
              })
            ) : (
              <Suspense
                key={isValidElement(node) ? node.key : undefined}
                fallback={child.props.fallback}
              >
                {node}
              </Suspense>
            ),
          )
        : isValidElement<{ children?: ReactNode }>(child) &&
            typeof child.type === "string" &&
            containsBlock(child.props.children)
          ? flatten(child.props.children)
          : [child],
  );
}
export function ScreenLayout({
  page: ownPage,
  children,
  className = "",
  defaultGrid,
  evidence,
  layout: sharedLayout,
  ...attributes
}: {
  page: string;
  evidence?: BlockEvidence;
  children: ReactNode;
  className?: string;
  defaultGrid?: HTMLAttributes<HTMLDivElement>;
  /** Shared documents can own the layout and persist it with their CAS version. */
  layout?: {
    blocks: BlockPrefs[];
    onChange: (blocks: BlockPrefs[]) => void;
    editing: boolean;
    columns?: Record<string, number>;
    widthOptions?: { value: string; label: string }[];
    onWidthChange?: (id: string, columns: number) => void;
    SelectComponent?: typeof Select;
  };
} & ComponentPropsWithRef<"div">) {
  const context = useExperience();
  const parentScope = useContext(BlockScope);
  // Saved report dashboards keep their shared editor and also support a personal view.
  const layout = sharedLayout?.editing ? sharedLayout : undefined;
  const inheritedPage = useContext(LayoutPage);
  const page =
    inheritedPage ??
    (defaultTabs[ownPage] ? `${ownPage}:${defaultTabs[ownPage]}` : ownPage);
  const projection = useBlockProjection();
  const embedded = useContext(BlockEmbedded);
  const address = useScreenAddress();
  const domId = useId();
  const [localEditing, setEditing] = useState(false),
    [drag, setDrag] = useState<string | null>(null),
    [announcement, announce] = useState(""),
    [stacked, setStacked] = useState<Set<string>>(() => new Set()),
    [slot, setSlot] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLDivElement | null>(null);
  const nodes = flatten(children);
  const blocks = nodes.filter(
    (n): n is ReactElement<Block> =>
      isValidElement<Block>(n) && n.type === ScreenBlock,
  );
  // «Настроить экран» is a page action: it lives in this route's PageHeader.
  // Claimed only once this layout really renders its toolbar (data may arrive later).
  const toolbarWanted =
    !embedded &&
    !projection &&
    !parentScope.pin &&
    !!context &&
    !layout &&
    blocks.length > 0;
  useLayoutEffect(() => {
    if (!toolbarWanted) return;
    const scope = root.current?.closest(".p23-route, main");
    const target = scope?.querySelector<HTMLElement>(
      ".page-header [data-layout-slot]",
    );
    if (!target || (target.dataset.layoutOwner && target.dataset.layoutOwner !== domId)) return;
    target.dataset.layoutOwner = domId;
    setSlot(target);
    return () => {
      if (target.dataset.layoutOwner === domId) delete target.dataset.layoutOwner;
      setSlot(null);
    };
  }, [domId, toolbarWanted]);
  const description = (block: ReactElement<Block>) => {
    const entry = block.props.source
      ? catalogBlock(
          block.props.source.route,
          block.props.source.block_id.split(".").slice(1).join("."),
          block.props.title,
        )
      : layoutBlockDescription(page, block.props.id, block.props.title);
    return entry ? { ...entry, href: block.props.href ?? entry.href } : undefined;
  };
  const editing = layout?.editing ?? localEditing;
  const WidthSelect = layout?.SelectComponent ?? Select;
  const saved =
    layout?.blocks ??
    migrateLayouts(context?.me.prefs.screen_layouts)[page]?.blocks ??
    sharedLayout?.blocks;
  const lastBlock = nodes.reduce<number>(
    (last, n, i) => (isValidElement(n) && n.type === ScreenBlock ? i : last),
    -1,
  );
  const prefs = reconcileBlocks(
    blocks.map((b) => b.props.id),
    saved ?? [],
    (id) => ({
      ...blockDefaults(id),
      width:
        blocks.find((b) => b.props.id === id)?.props.defaultWidth ?? "full",
    }),
  );
  const pinFor = (block: ReactElement<Block>): PinnedBlock | undefined => {
    if (block.props.source) return block.props.source;
    if (page === "home") return;
    if (parentScope.pin) return parentScope.pin;
    const entry = description(block);
    if (!entry) return;
    const url = new URL(address, "https://platform.invalid");
    const family = page.startsWith("supply-") ? "supply" : page.split(":")[0];
    const tab = page.startsWith("supply-") ? page.slice(7) : page.split(":")[1];
    return {
      block_id: entry.id,
      route: url.pathname,
      tab: family === "dashboard" ? "dashboards" : tab,
      filters:
        family === "dashboard"
          ? { dashboard: page.slice(10) }
          : family === "sales" && tab === "prices" && page.split(":")[2]
            ? { priceTab: page.split(":")[2] }
            : {},
      added_at: new Date().toISOString(),
    };
  };
  if (embedded || (parentScope.pin && !projection))
    return (
      <div {...attributes} className={className}>
        {children}
      </div>
    );
  if (projection) {
    const selected = blocks.find(
      (block) => description(block)?.id === projection.block_id,
    );
    if (!selected)
      return (
        <>
          {nodes.filter(
            (node) => !isValidElement(node) || node.type !== ScreenBlock,
          )}
        </>
      );
    return (
      <BlockScope.Provider
        value={{
          block: description(selected),
          evidence: selected.props.evidence ?? evidence,
          pin: projection,
        }}
      >
        <ProjectedContent title={selected.props.title}>
          {selected.props.children}
        </ProjectedContent>
      </BlockScope.Provider>
    );
  }
  if ((!context && !layout) || !blocks.length)
    return (
      <div {...attributes} className={className}>
        {children}
      </div>
    );
  const save = (next: BlockPrefs[]) =>
    layout
      ? layout.onChange(next)
      : context!.update((current) => ({
          screen_layouts: {
            ...migrateLayouts(current.screen_layouts),
            [page]: { blocks: next },
          },
        }));
  const patch = (id: string, patch: Partial<BlockPrefs>) =>
    save(prefs.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  const move = (id: string, target: number) => {
    const next = moveBlock(prefs, id, target);
    save(next);
    announce(
      t.moved(
        blocks.find((b) => b.props.id === id)!.props.title,
        next.findIndex((b) => b.id === id) + 1,
        next.length,
      ),
    );
  };
  const blockOf = (id: string) => blocks.find((block) => block.props.id === id)!;
  const visible = prefs.filter((b) => !b.hidden);
  // H17 §3–4: one 12-column grid. A width equal to the block's default is the
  // universal format: rows of such blocks are balanced (see useRowBalance) and
  // a row never ends with an empty tail. Other widths are the user's choice.
  const automatic = (b: BlockPrefs) =>
    !layout && b.width === (blockOf(b.id).props.defaultWidth ?? "full");
  const packed = (table: Record<BlockPrefs["width"], number>) =>
    packRows(
      visible.map((b) => ({
        id: b.id,
        span: table[b.width ?? "full"] ?? 12,
        stacked: !!b.collapsed || (automatic(b) && stacked.has(b.id)),
      })),
    );
  const desktop = packed(WIDTH_SPAN),
    tablet = packed(TABLET_SPAN);
  const balanced = desktop.rows.filter(
    (row) => row.length > 1 && row.every((id) => automatic(prefs.find((b) => b.id === id)!)),
  );
  const toolbar = !layout && (
    <div className="p23-layout-toolbar">
      <Button
        aria-pressed={editing}
        aria-label={editing ? t.finish : t.configure}
        icon={<SlidersHorizontal size={16} aria-hidden="true" />}
        onClick={() => setEditing(!editing)}
      >
        <span className="p23-toolbar-label">{editing ? t.finish : t.configure}</span>
      </Button>
      {editing && (
        <Button
          onClick={() => {
            context!.update((current) => {
              const next = migrateLayouts(current.screen_layouts);
              delete next[page];
              return { screen_layouts: next };
            });
          }}
        >
          {t.reset}
        </Button>
      )}
    </div>
  );
  return (
    <div
      {...attributes}
      ref={root}
      className={`${className} p23-layout-root`}
      data-layout={page}
    >
      <RowBalance
        root={root}
        rows={balanced}
        onUnbalanced={(ids) =>
          setStacked((current) =>
            ids.every((id) => current.has(id))
              ? current
              : new Set([...current, ...ids]),
          )
        }
      />
      {nodes
        .filter(
          (node, index) =>
            index < lastBlock &&
            (!isValidElement(node) || node.type !== ScreenBlock),
        )
        .map((node, index) => (
          <div className="p23-static" key={`static:${index}`}>
            {node}
          </div>
        ))}
      {toolbar && (slot ? createPortal(toolbar, slot) : toolbar)}
      {editing && !layout && (
        <div className="p23-layout-settings card">
          <p className="small muted">{t.layoutHint}</p>
          <div className="p23-layout-options">
            {prefs.map((b) => (
              <label key={b.id} className="p23-layout-option">
                <Checkbox
                  checked={!b.hidden}
                  onChange={(v) => patch(b.id, { hidden: !v })}
                  label={blockOf(b.id).props.title}
                />
                <span>{blockOf(b.id).props.title}</span>
              </label>
            ))}
          </div>
        </div>
      )}
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
      {!saved && !editing && defaultGrid ? (
        <div {...defaultGrid}>
          {blocks.map((block) => (
            <BlockScope.Provider key={block.props.id} value={{ block: description(block), evidence: block.props.evidence ?? evidence,
                pin: pinFor(block),
                hide: () => patch(block.props.id, { hidden: true }),
              }}
            >
              <BlockMenu hide={() => patch(block.props.id, { hidden: true })}>
                <section
                  aria-label={block.props.title}
                  data-block={block.props.id}
                >
                  {block.props.children}
                </section>
              </BlockMenu>
            </BlockScope.Provider>
          ))}
        </div>
      ) : (
        <div className="p23-layout-grid" data-editing={editing || undefined}>
          {visible.map((b) => {
            const block = blockOf(b.id);
            const index = prefs.findIndex((p) => p.id === b.id);
            const collapse = !layout
              ? {
                  collapsed: !!b.collapsed,
                  toggle: () => patch(b.id, { collapsed: !b.collapsed }),
                }
              : undefined;
            return (
              <BlockScope.Provider key={b.id} value={{ block: description(block), evidence: block.props.evidence ?? evidence,
                  pin: pinFor(block),
                  hide: !layout ? () => patch(b.id, { hidden: true }) : undefined,
                  collapse,
                }}
              >
                <BlockMenu href={block.props.href}
                  hide={
                    !layout ? () => patch(b.id, { hidden: true }) : undefined
                  }
                >
                  <section
                    className={`p23-block p23-width-${b.width} ${drag === b.id ? "p23-dragging" : ""}`}
                    aria-label={block.props.title}
                    data-block={b.id}
                    data-collapsed={b.collapsed || undefined}
                    data-stacked={
                      automatic(b) && stacked.has(b.id) ? true : undefined
                    }
                    style={
                      (layout
                        ? { gridColumn: `span ${layout.columns?.[b.id] ?? 12}` }
                        : {
                            "--span": desktop.spans[b.id],
                            "--span-t": tablet.spans[b.id],
                          }) as CSSProperties
                    }
                    onDragOver={(e) => {
                      if (editing && e.dataTransfer.types.includes("application/slimteam-block")) e.preventDefault();
                    }}
                    onDrop={(e) => {
                      if (!editing || !e.dataTransfer.types.includes("application/slimteam-block")) return;
                      const id = e.dataTransfer.getData(
                        "application/slimteam-block",
                      );
                      if (!prefs.some((p) => p.id === id)) return;
                      e.preventDefault();
                      e.stopPropagation();
                      move(id, index);
                      setDrag(null);
                    }}
                  >
                    {editing && (
                      <div className="p23-block-toolbar">
                        <Button
                          className="p23-drag-handle"
                          draggable
                          aria-label={`${t.move}: ${block.props.title}`}
                          onDragStart={(e) => {
                            setDrag(b.id);
                            e.dataTransfer.effectAllowed = "move";
                            e.dataTransfer.setData(
                              "application/slimteam-block",
                              b.id,
                            );
                          }}
                          onDragEnd={() => setDrag(null)}
                          onKeyDown={(e) => {
                            if (
                              [
                                "ArrowUp",
                                "ArrowLeft",
                                "ArrowDown",
                                "ArrowRight",
                              ].includes(e.key)
                            ) {
                              e.preventDefault();
                              move(
                                b.id,
                                index +
                                  (["ArrowUp", "ArrowLeft"].includes(e.key)
                                    ? -1
                                    : 1),
                              );
                            }
                          }}
                        >
                          <GripVertical size={16} />
                          {block.props.title}
                        </Button>
                        <Button
                          variant="ghost"
                          aria-label={`${t.up}: ${block.props.title}`}
                          disabled={index === 0}
                          onClick={() => move(b.id, index - 1)}
                        >
                          <ChevronUp size={14} />
                          <span className="p23-mobile-move">{t.up}</span>
                        </Button>
                        <Button
                          variant="ghost"
                          aria-label={`${t.down}: ${block.props.title}`}
                          disabled={index === prefs.length - 1}
                          onClick={() => move(b.id, index + 1)}
                        >
                          <ChevronDown size={14} />
                          <span className="p23-mobile-move">{t.down}</span>
                        </Button>
                        <span className="p23-width-control">
                          <WidthSelect
                            label={`${t.width}: ${block.props.title}`}
                            value={
                              layout?.onWidthChange
                                ? String(layout.columns?.[b.id] ?? 12)
                                : (b.width ?? "full")
                            }
                            options={
                              layout?.widthOptions ??
                              Object.entries(t.widths).map(([value, label]) => ({
                                value,
                                label:
                                  value === (block.props.defaultWidth ?? "full")
                                    ? `${label} · ${t.byDefault}`
                                    : label,
                              }))
                            }
                            onChange={(v) =>
                              layout?.onWidthChange
                                ? layout.onWidthChange(b.id, Number(v))
                                : patch(b.id, {
                                    width: v as BlockPrefs["width"],
                                  })
                            }
                          />
                        </span>
                        {collapse && (
                          <IconButton
                            label={`${b.collapsed ? t.expand : t.collapse}: ${block.props.title}`}
                            aria-expanded={!b.collapsed}
                            onClick={collapse.toggle}
                          >
                            {b.collapsed ? (
                              <ChevronDown size={14} />
                            ) : (
                              <ChevronUp size={14} />
                            )}
                          </IconButton>
                        )}
                        {!layout && (
                          <IconButton
                            label={`${t.hide}: ${block.props.title}`}
                            onClick={() => patch(b.id, { hidden: true })}
                          >
                            <EyeOff size={14} />
                          </IconButton>
                        )}
                      </div>
                    )}
                    {b.collapsed && collapse ? (
                      <CollapsedBlock
                        title={block.props.title}
                        expand={collapse.toggle}
                      />
                    ) : (
                      <div className="p23-block-content">
                        {block.props.children}
                      </div>
                    )}
                  </section>
                </BlockMenu>
              </BlockScope.Provider>
            );
          })}
        </div>
      )}
      {!layout && prefs.some((block) => block.hidden) && (
        <section className="card p23-hidden-blocks" aria-label={blockText.hidden}>
          <div className="card-heading">
            <div className="card-heading-text">
              <h2>{blockText.hidden}</h2>
            </div>
          </div>
          <ul className="block-list">
            {prefs
              .filter((block) => block.hidden)
              .map((block) => (
                <li className="block-row" key={block.id}>
                  <span className="block-row-text">{blockOf(block.id).props.title}</span>
                  <span className="row-actions">
                    <Button
                      size="compact"
                      onClick={() => patch(block.id, { hidden: false })}
                    >
                      {blockText.show}
                    </Button>
                  </span>
                </li>
              ))}
          </ul>
        </section>
      )}
      {nodes.slice(lastBlock + 1).map((n, i) => (
        <div className="p23-static" key={i}>
          {n}
        </div>
      ))}
    </div>
  );
}
/** Header-only frame of a collapsed block: the expand control stays inside the card. */
function CollapsedBlock({ title, expand }: { title: string; expand: () => void }) {
  return (
    <div className="p23-block-content">
      <Card
        title={title}
        className="block-collapsed"
        aside={
          <IconButton
            label={`${t.expand}: ${title}`}
            aria-expanded={false}
            onClick={expand}
          >
            <ChevronDown size={16} />
          </IconButton>
        }
      >
        {null}
      </Card>
    </div>
  );
}
/** Natural (unstretched) height of a block: card height minus the slack a row adds. */
export function naturalHeight(section: HTMLElement) {
  const content = section.querySelector<HTMLElement>(":scope > .p23-block-content");
  if (!content) return section.getBoundingClientRect().height;
  let card = content.firstElementChild as HTMLElement | null;
  while (card && !card.classList.contains("card") && card.children.length === 1)
    card = card.firstElementChild as HTMLElement | null;
  if (!card || !card.classList.contains("card"))
    return content.scrollHeight;
  const box = card.getBoundingClientRect();
  const style = getComputedStyle(card);
  const inner = box.bottom - parseFloat(style.paddingBottom) - parseFloat(style.borderBottomWidth);
  const children = [...card.children].filter(
    (child): child is HTMLElement =>
      child instanceof HTMLElement &&
      getComputedStyle(child).position !== "absolute" &&
      getComputedStyle(child).display !== "none",
  );
  const last = children.at(-1);
  if (!last) return box.height;
  let slack = inner - last.getBoundingClientRect().bottom - parseFloat(getComputedStyle(last).marginBottom);
  const footer = children.find((child) => child.classList.contains("card-footer"));
  if (footer) slack += parseFloat(getComputedStyle(footer).marginTop);
  return box.height - Math.max(0, slack);
}
const BALANCE_LIMIT = 48;
/**
 * Default-width rows whose blocks differ in natural height by more than 48 px
 * would leave an empty area in the shorter card; such blocks are stacked.
 */
function RowBalance({
  root,
  rows,
  onUnbalanced,
}: {
  root: { current: HTMLDivElement | null };
  rows: string[][];
  onUnbalanced: (ids: string[]) => void;
}) {
  const key = JSON.stringify(rows);
  const report = useRef(onUnbalanced);
  report.current = onUnbalanced;
  useLayoutEffect(() => {
    const element = root.current;
    if (!element || !rows.length || typeof ResizeObserver === "undefined") return;
    let frame = 0;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        for (const row of rows) {
          const sections = row
            .map((id) => element.querySelector<HTMLElement>(`:scope > .p23-layout-grid > [data-block="${CSS.escape(id)}"]`))
            .filter((section): section is HTMLElement => !!section);
          if (sections.length !== row.length) continue;
          // Only a row that is really side by side at this width is compared.
          const tops = sections.map((section) => Math.round(section.getBoundingClientRect().top));
          if (tops.some((top) => top !== tops[0])) continue;
          if (sections.some((section) => section.querySelector('[aria-busy="true"],.skeleton')))
            continue;
          const heights = sections.map(naturalHeight);
          if (Math.max(...heights) - Math.min(...heights) > BALANCE_LIMIT)
            report.current(row);
        }
      });
    };
    const resize = new ResizeObserver(measure);
    const observeAll = () => {
      resize.disconnect();
      for (const row of rows)
        for (const id of row) {
          const section = element.querySelector<HTMLElement>(`:scope > .p23-layout-grid > [data-block="${CSS.escape(id)}"]`);
          if (!section) continue;
          resize.observe(section);
          section
            .querySelectorAll<HTMLElement>(":scope > .p23-block-content, :scope > .p23-block-content > *, :scope > .p23-block-content .card > *")
            .forEach((child) => resize.observe(child));
        }
      measure();
    };
    const mutations = new MutationObserver(observeAll);
    mutations.observe(element, { childList: true, subtree: true });
    observeAll();
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      mutations.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return null;
}
