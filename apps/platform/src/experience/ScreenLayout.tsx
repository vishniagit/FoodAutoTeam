import { BlockMenu } from "../ui/BlockMenu";
import { BlockScope, type BlockEvidence } from "../ui/BlockMenu-model";
import { catalogBlock } from "./block-catalog";
import {
  Children,
  Fragment,
  isValidElement,
  useState,
  type ReactElement,
  type ReactNode,
  type HTMLAttributes,
} from "react";
import { GripVertical, ChevronUp, ChevronDown, EyeOff } from "lucide-react";
import { Button, Checkbox, IconButton, Select } from "../ui/primitives";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "./context";
import { moveBlock, reconcileBlocks, type BlockPrefs } from "./model";
type Block = {
  id: string;
  title: string;
  children: ReactNode;
  defaultWidth?: BlockPrefs["width"];
  evidence?: BlockEvidence;
  href?: string;
};
export function ScreenBlock({ children, id, title }: Block) {
  return <BlockMenu title={title}><div data-screen-block={id}>{children}</div></BlockMenu>;
}
function flatten(children: ReactNode): ReactNode[] {
  return Children.toArray(children).flatMap((child) =>
    isValidElement<{ children?: ReactNode }>(child) && child.type === Fragment
      ? flatten(child.props.children)
      : [child],
  );
}
export function ScreenLayout({
  page,
  children,
  className = "",
  defaultGrid,
  evidence,
  layout,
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
} & HTMLAttributes<HTMLDivElement>) {
  const context = useExperience();
  const [localEditing, setEditing] = useState(false),
    [drag, setDrag] = useState<string | null>(null),
    [announcement, announce] = useState("");
  const nodes = flatten(children);
  const blocks = nodes.filter(
    (n): n is ReactElement<Block> =>
      isValidElement<Block>(n) && n.type === ScreenBlock,
  );
  const description = (block: ReactElement<Block>) => {
    const entry = catalogBlock(page, page.startsWith("dashboard:") ? "widget" : block.props.id, block.props.title);
    return entry ? { ...entry, href: block.props.href ?? entry.href } : undefined;
  };
  const editing = layout?.editing ?? localEditing;
  const WidthSelect = layout?.SelectComponent ?? Select;
  const saved =
    layout?.blocks ?? context?.me.prefs.screen_layouts?.[page]?.blocks;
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
  if ((!context && !layout) || !blocks.length)
    return (
      <div {...attributes} className={className}>
        {children}
      </div>
    );
  const save = (next: BlockPrefs[]) =>
    layout
      ? layout.onChange(next)
      : context!.update({
          screen_layouts: {
            ...context!.me.prefs.screen_layouts,
            [page]: { blocks: next },
          },
        });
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
      {!layout && (
        <div className="p23-layout-toolbar">
          <Button aria-pressed={editing} onClick={() => setEditing(!editing)}>
            {editing ? t.finish : t.configure}
          </Button>
          {editing && (
            <Button
              onClick={() => {
                const next = { ...context!.me.prefs.screen_layouts };
                delete next[page];
                context!.update({ screen_layouts: next });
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
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
      {!saved && !editing && defaultGrid ? (
        <div {...defaultGrid}>
          {blocks.map((block) => (
            <BlockScope.Provider key={block.props.id} value={{ block: description(block), evidence: block.props.evidence ?? evidence, hide: () => patch(block.props.id, { hidden: true }) }}>
              <BlockMenu hide={() => patch(block.props.id, { hidden: true })}><div>{block.props.children}</div></BlockMenu>
            </BlockScope.Provider>
          ))}
        </div>
      ) : (
        <div className="p23-layout-grid">
          {nodes
            .filter(
              (n, i) =>
                i < lastBlock && (!isValidElement(n) || n.type !== ScreenBlock),
            )
            .map((n, i) => (
              <div className="p23-static" key={i}>
                {n}
              </div>
            ))}
          {prefs
            .filter((b) => !b.hidden)
            .map((b) => {
              const block = blocks.find((block) => block.props.id === b.id)!;
              const index = prefs.findIndex((p) => p.id === b.id);
              return (
                <BlockScope.Provider key={b.id} value={{ block: description(block), evidence: block.props.evidence ?? evidence, hide: !layout ? () => patch(b.id, { hidden: true }) : undefined }}>
                <BlockMenu href={block.props.href} hide={!layout ? () => patch(b.id, { hidden: true }) : undefined}><section
                  className={`p23-block p23-width-${b.width} ${drag === b.id ? "p23-dragging" : ""}`}
                  aria-label={block.props.title}
                  data-block={b.id}
                  style={
                    layout
                      ? { gridColumn: `span ${layout.columns?.[b.id] ?? 12}` }
                      : undefined
                  }
                  onDragOver={(e) => {
                    if (editing) e.preventDefault();
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    const id = e.dataTransfer.getData(
                      "application/slimteam-block",
                    );
                    if (editing && prefs.some((p) => p.id === id))
                      move(id, index);
                    setDrag(null);
                  }}
                >
                  <div className="p23-block-toolbar">
                    {editing && (
                      <>
                        <Button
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
                        <IconButton
                          label={`${t.up}: ${block.props.title}`}
                          disabled={index === 0}
                          onClick={() => move(b.id, index - 1)}
                        >
                          <ChevronUp size={14} />
                        </IconButton>
                        <IconButton
                          label={`${t.down}: ${block.props.title}`}
                          disabled={index === prefs.length - 1}
                          onClick={() => move(b.id, index + 1)}
                        >
                          <ChevronDown size={14} />
                        </IconButton>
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
                        aria-controls={`${page}-${b.id}`}
                        aria-label={`${b.collapsed ? t.expand : t.collapse}: ${block.props.title}`}
                        onClick={() => patch(b.id, { collapsed: !b.collapsed })}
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
                    <div id={`${page}-${b.id}`} className="p23-block-content">
                      {block.props.children}
                    </div>
                  </div>
                </section></BlockMenu></BlockScope.Provider>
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
