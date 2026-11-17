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
  Suspense,
  cloneElement,
  type ReactElement,
  type ReactNode,
  type HTMLAttributes,
  type ComponentPropsWithRef,
} from "react";
import { GripVertical, ChevronUp, ChevronDown, EyeOff } from "lucide-react";
import { Button, Checkbox, IconButton, Select } from "../ui/primitives";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "./context";
import { moveBlock, reconcileBlocks, type BlockPrefs } from "./model";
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
    [announcement, announce] = useState("");
  const nodes = flatten(children);
  const blocks = nodes.filter(
    (n): n is ReactElement<Block> =>
      isValidElement<Block>(n) && n.type === ScreenBlock,
  );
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
    [
      ...(saved ?? []),
      ...blocks.map((b) => ({
        id: b.props.id,
        width: b.props.defaultWidth ?? "full",
        hidden: false,
        collapsed: false,
      })),
    ],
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
  return (
    <div
      {...attributes}
      className={`${className} p23-layout-root`}
      data-layout={page}
    >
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
      {!layout && (
        <div className="p23-layout-toolbar">
          <Button aria-pressed={editing} onClick={() => setEditing(!editing)}>
            {editing ? t.finish : t.configure}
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
      )}
      {editing && !layout && (
        <div className="p23-layout-settings">
          <p className="small muted">{t.layoutHint}</p>
          {prefs.map((b) => (
            <label key={b.id} className="p23-layout-option">
              <Checkbox
                checked={!b.hidden}
                onChange={(v) => patch(b.id, { hidden: !v })}
                label={
                  blocks.find((block) => block.props.id === b.id)!.props.title
                }
              />
              <span>
                {blocks.find((block) => block.props.id === b.id)!.props.title}
              </span>
            </label>
          ))}
        </div>
      )}
      {!layout && prefs.some((block) => block.hidden) && (
        <div className="p23-hidden-blocks" aria-label={blockText.hidden}>
          <strong>{blockText.hidden}</strong>
          {prefs
            .filter((block) => block.hidden)
            .map((block) => (
              <div className="p23-layout-option" key={block.id}>
                <span>
                  {
                    blocks.find((node) => node.props.id === block.id)!.props
                      .title
                  }
                </span>
                <Button onClick={() => patch(block.id, { hidden: false })}>
                  {blockText.show}
                </Button>
              </div>
            ))}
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
        <div className="p23-layout-grid">
          {prefs
            .filter((b) => !b.hidden)
            .map((b) => {
              const block = blocks.find((block) => block.props.id === b.id)!;
              const index = prefs.findIndex((p) => p.id === b.id);
              return (
                <BlockScope.Provider key={b.id} value={{ block: description(block), evidence: block.props.evidence ?? evidence,
                    pin: pinFor(block),
                    hide: !layout ? () => patch(b.id, { hidden: true }) : undefined,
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
                  style={
                    layout
                      ? { gridColumn: `span ${layout.columns?.[b.id] ?? 12}`,
                            }
                      : undefined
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
                  <div className="p23-block-toolbar">
                    {editing && (
                      <>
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
                              Object.entries(t.widths).map(
                                ([value, label]) => ({ value, label }),
                              )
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
                        {!layout && (
                          <IconButton
                            label={`${t.hide}: ${block.props.title}`}
                            onClick={() => patch(b.id, { hidden: true })}
                          >
                            <EyeOff size={14} />
                          </IconButton>
                        )}
                      </>
                    )}
                    {!layout && (
                      <Button
                        variant="ghost"
                        aria-expanded={!b.collapsed}
                            aria-controls={`${domId}-${b.id}`}
                            aria-label={`${b.collapsed ? t.expand : t.collapse}: ${block.props.title}`}
                        onClick={() => patch(b.id, { collapsed: !b.collapsed })
                            }
                          >
                        {b.collapsed ? (
                          <ChevronDown size={14} />
                        ) : (
                          <ChevronUp size={14} />
                        )}
                        <span>
                          {b.collapsed && !editing
                            ? block.props.title
                            : b.collapsed
                              ? t.expand
                              : t.collapse}
                        </span>
                      </Button>
                    )}
                  </div>
                  <div
                    className="p23-collapse"
                    data-collapsed={b.collapsed ?? false}
                    inert={b.collapsed ?? false}
                    aria-hidden={b.collapsed ?? false}
                  >
                    <div
                          id={`${domId}-${b.id}`}
                          className="p23-block-content"
                        >
                          {block.props.children}
                    </div>
                  </div>
                    </section>
                  </BlockMenu>
                </BlockScope.Provider>
              );
            })}
        </div>
      )}
      {nodes.slice(lastBlock + 1).map((n, i) => (
        <div className="p23-static" key={i}>
          {n}
        </div>
      ))}
    </div>
  );
}
