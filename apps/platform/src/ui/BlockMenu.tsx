import { useAIAvailability } from "./AIAvailability";
import {
  cloneElement,
  lazy,
  Suspense,
  useContext,
  useEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type ReactElement,
} from "react";
import * as Menu from "@radix-ui/react-dropdown-menu";
import * as Tooltip from "@radix-ui/react-tooltip";
import {
  ArrowUpRight,
  Calculator,
  ChevronDown,
  ChevronUp,
  Info,
  Copy,
  Download,
  ListTodo,
  Sparkles,
  EyeOff,
  MoreHorizontal,
  Pin,
  PinOff,
} from "lucide-react";
import { toast } from "sonner";
import { useExperience } from "../experience/context";
import { useScreenActive, useScreenAddress } from "../experience/address";
import {
  catalogBlock,
  metricBlock,
  type BlockDescription,
} from "../experience/block-catalog";
import {
  BlockScope,
  blockCopy as t,
  detailAddress,
  periodLabel,
  shownText,
  tableTSV,
  type BlockEvidence,
} from "./BlockMenu-model";
import { BlockMenuPanel } from "./BlockMenuPanel";
import "./BlockMenu.css";
import { blockText, PIN_LIMIT, samePin, togglePin } from "../experience/blocks";
const Task = lazy(() => import("./BlockMenuTask"));
function BlockAIAction({ run }: { run: () => void }) {
  const availability = useAIAvailability("block_explain", t.ai);
  return (
    <>
      <Menu.Item className="menu-item" disabled={!availability.available} onSelect={run}>
        <Sparkles size={16} aria-hidden="true" />
        <span>{t.ai}</span>
      </Menu.Item>
      {availability.settings ? (
        <Menu.Item asChild className="menu-item">
          <a href={availability.settings.href}>{availability.message} {availability.settings.link}</a>
        </Menu.Item>
      ) : availability.show ? (
        <Menu.Item className="menu-item" disabled>{availability.message}</Menu.Item>
      ) : null}
    </>
  );
}

const BlockAI = lazy(() => import("../sections/ai/BlockAI"));
import type { BlockContext } from "../sections/ai/draft";
export type BlockMenuProps = {
  children: ReactElement<HTMLAttributes<HTMLElement>>;
  block?: BlockDescription;
  title?: string;
  kind?: "card" | "kpi" | "chart" | "table";
  evidence?: BlockEvidence;
  href?: string;
  copyValue?: string;
  download?: () => unknown;
  copyTable?: () => string;
  hide?: () => void;
  align?: "start" | "end";
  /** Extra block actions that do not fit in the header (rules §1–2). */
  actions?: {
    label: string;
    run?: (trigger: HTMLButtonElement | null) => unknown;
    icon?: typeof Pin;
    danger?: boolean;
  }[];
};
function editable(target: EventTarget | null) {
  return (
    target instanceof Element &&
    !!target.closest(
      'input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]',
    )
  );
}
export function BlockMenu({
  children,
  block: supplied,
  title,
  kind = "card",
  evidence: suppliedEvidence,
  href,
  copyValue,
  download,
  copyTable,
  hide: suppliedHide,
  align = "start",
  actions = [],
}: BlockMenuProps) {
  const parent = useContext(BlockScope),
    experience = useExperience(),
    address = useScreenAddress(),
    active = useScreenActive();
  const baseBlock =
    supplied ??
    (parent.block
      ? { ...parent.block, title: title || parent.block.title }
      : catalogBlock(address, kind, title, kind));
  const block =
    baseBlock && kind === "kpi"
      ? metricBlock(baseBlock, title || baseBlock.title)
      : baseBlock;
  const evidence = suppliedEvidence
    ? {
        ...suppliedEvidence,
        source: suppliedEvidence.source ?? parent.evidence?.source,
        period: suppliedEvidence.period ?? parent.evidence?.period,
        filters: suppliedEvidence.filters ?? parent.evidence?.filters,
      }
    : parent.evidence;
  const hide = suppliedHide ?? parent.hide;
  const collapse = parent.collapse;
  const pins = experience?.me.prefs?.pinned_blocks ?? [];
  const pinned = !!parent.pin && pins.some((pin) => samePin(pin, parent.pin!));
  const pin = () => {
    if (!experience || !parent.pin) return;
    if (!pinned && pins.length >= PIN_LIMIT) {
      toast.error(blockText.limit);
      return;
    }
    experience.update((current) => ({
      pinned_blocks: togglePin(current.pinned_blocks ?? [], parent.pin!),
    }));
  };
  const [open, setOpen] = useState(false),
    [panel, setPanel] = useState<"how" | "what">(),
    [task, setTask] = useState(false);
  const [point, setPoint] = useState<{ x: number; y: number }>();
  const [aiContext, setAIContext] = useState<BlockContext>();
  const [hasTable, setHasTable] = useState(false);
  // Header actions that did not fit the header row on a narrow screen (Card).
  const [moved, setMoved] = useState<{ label: string; run: () => void }[]>([]);
  const collect = (host: HTMLElement) =>
    setMoved(
      [
        ...host.querySelectorAll<HTMLElement>(
          ":scope > .card-heading > .card-actions[data-overflow] :is(button, a[href])",
        ),
      ].map((element) => ({
        label:
          element.getAttribute("aria-label") ||
          element.textContent?.trim() ||
          t.detail,
        run: () => element.click(),
      })),
    );
  const root = useRef<HTMLElement | null>(null),
    trigger = useRef<HTMLButtonElement>(null),
    origin = useRef<HTMLElement | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined),
    start = useRef<{ x: number; y: number } | undefined>(undefined),
    held = useRef(false);
  const cancel = () => {
    clearTimeout(timer.current);
    timer.current = undefined;
  };
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (!active) {
      cancel();
    }
  }, [active]);
  if (!block) return children;
  const period = evidence?.period || periodLabel(address);
  const detail = href || block.drill || block.href;
  const destination = detail
    ? detailAddress(detail, address, evidence?.filters)
    : undefined;
  const go = (path: string) => {
    setPanel(undefined);
    if (experience) experience.go(path);
    else location.assign(path);
  };
  const selected = () => !!window.getSelection()?.toString().trim();
  const own = (target: EventTarget | null) =>
    target instanceof Element &&
    target.closest("[data-block-menu]") ===
      trigger.current?.closest("[data-block-menu]");
  function show(element: HTMLElement, x?: number, y?: number) {
    root.current = element;
    origin.current =
      document.activeElement instanceof HTMLElement &&
      element.contains(document.activeElement)
        ? document.activeElement
        : trigger.current;
    setHasTable(!!element.querySelector("table"));
    collect(element);
    setPoint(x === undefined ? undefined : { x, y: y! });
    setOpen(true);
  }
  const run = (action: () => unknown) => {
    Promise.resolve()
      .then(action)
      .catch(() => toast.error(t.failed));
  };
  const copy = async (value: string) => {
    await navigator.clipboard.writeText(value);
    toast.success(t.copied);
  };
  const ai = () => {
    const url = new URL(
      detailAddress(address, address, evidence?.filters),
      location.origin,
    );
    const filters = Object.fromEntries(
      [...url.searchParams].filter(([key]) =>
        /^(provider|category|sku|sku_id|compare|q|brand|status|warehouse|stock_level|abc)$/.test(
          key,
        ),
      ),
    );
    setAIContext({ block_id: block.id, title: block.title, period, filters,
      values: root.current ? shownText(root.current).slice(0, 6000) : "",
    });
  };
  const menuAction = (action: NonNullable<BlockMenuProps["actions"]>[number]) =>
    ({ ...action, icon: action.icon ?? ArrowUpRight });
  const groups = [
    [...moved, ...actions.filter((action) => !action.danger)].map(menuAction),
    [
      ...(destination
        ? [{ label: t.detail, icon: ArrowUpRight, run: () => go(destination) }]
        : []),
      ...(!destination
        ? [{ label: t.what, icon: Info, run: () => setPanel("what") }]
        : []),
      { label: t.how, icon: Calculator, run: () => setPanel("how") },
      ...(destination
        ? [{ label: t.what, icon: Info, run: () => setPanel("what") }]
        : []),
    ],
    [
      ...(kind === "kpi"
        ? [
            {
              label: t.copyValue,
              icon: Copy,
              run: () =>
                copy(
                  copyValue ??
                    (root.current?.querySelector("strong")
                      ? shownText(root.current.querySelector("strong")!)
                      : ""),
                ),
            },
          ]
        : []),
      ...(hasTable || copyTable
        ? [
            {
              label: t.copyTable,
              icon: Copy,
              run: () => {
                if (copyTable) return copy(copyTable());
                const table = root.current?.querySelector("table");
                if (table) return copy(tableTSV(table));
              },
            },
          ]
        : []),
      ...(download
        ? [{ label: t.download, icon: Download, run: download }]
        : []),
    ],
    [
      ...(experience?.me.permissions.includes("tasks.write")
        ? [{ label: t.task, icon: ListTodo, run: () => setTask(true) }]
        : []),
      ...(experience?.me.permissions.includes("reports.read") ? [{ label: t.ai, icon: Sparkles, run: ai }] : []),
    ],
    [
      ...(parent.pin && experience
        ? [
            {
              label: pinned ? blockText.unpin : blockText.pin,
              icon: pinned ? PinOff : Pin,
              run: pin,
            },
          ]
        : []),
      ...(collapse
        ? [
            {
              label: collapse.collapsed ? t.expand : t.collapse,
              icon: collapse.collapsed ? ChevronDown : ChevronUp,
              run: collapse.toggle,
            },
          ]
        : []),
      ...(hide ? [{ label: t.hide, icon: EyeOff, run: hide }] : []),
    ],
    actions.filter((action) => action.danger).map(menuAction),
  ].filter((group) => group.length);
  return (
    <Menu.Root
      open={open && active}
      onOpenChange={(value) => {
        if (value) {
          const host =
            trigger.current?.closest<HTMLElement>("[data-block-menu]");
          if (host) {
            root.current = host;
            origin.current = trigger.current;
            setHasTable(!!host.querySelector("table"));
            collect(host);
          }
        }
        setOpen(value);
        if (!value) setPoint(undefined);
      }}
      modal={false}
    >
      {cloneElement(children, {
        ...({ "data-block-menu": block.id } as HTMLAttributes<HTMLElement>),
        className: `${children.props.className || ""} block-menu-host`,
        onContextMenu: (event) => {
          children.props.onContextMenu?.(event);
          if (
            event.defaultPrevented ||
            event.shiftKey ||
            editable(event.target) ||
            selected() ||
            !own(event.target)
          )
            return;
          event.preventDefault();
          event.stopPropagation();
          show(event.currentTarget, event.clientX, event.clientY);
        },
        onPointerDown: (event) => {
          children.props.onPointerDown?.(event);
          if (
            event.pointerType !== "touch" ||
            editable(event.target) ||
            selected() ||
            !own(event.target) ||
            (event.target instanceof Element &&
              event.target.closest("button,a,[role=button]"))
          )
            return;
          cancel();
          held.current = false;
          start.current = { x: event.clientX, y: event.clientY };
          const element = event.currentTarget;
          timer.current = setTimeout(() => {
            if (!selected()) {
              held.current = true;
              show(element, event.clientX, event.clientY);
            }
          }, 500);
        },
        onPointerMove: (event) => {
          children.props.onPointerMove?.(event);
          if (
            start.current &&
            Math.hypot(
              event.clientX - start.current.x,
              event.clientY - start.current.y,
            ) > 10
          )
            cancel();
        },
        onPointerUp: (event) => {
          children.props.onPointerUp?.(event);
          cancel();
          start.current = undefined;
          if (held.current)
            setTimeout(() => {
              held.current = false;
            }, 0);
        },
        onPointerCancel: (event) => {
          children.props.onPointerCancel?.(event);
          cancel();
          start.current = undefined;
          held.current = false;
        },
        onClickCapture: (event) => {
          children.props.onClickCapture?.(event);
          if (held.current) {
            event.preventDefault();
            event.stopPropagation();
            held.current = false;
          }
        },
        onKeyDown: (event) => {
          children.props.onKeyDown?.(event);
          if (
            !event.defaultPrevented &&
            own(event.target) &&
            !editable(event.target) &&
            !selected() &&
            (event.key === "ContextMenu" ||
              (event.shiftKey && event.key === "F10"))
          ) {
            event.preventDefault();
            event.stopPropagation();
            show(event.currentTarget);
          }
        },
        children: (
          <>
            {children.props.children}
            <Tooltip.Provider delayDuration={600}>
              <Tooltip.Root>
                <Tooltip.Trigger asChild>
                  <Menu.Trigger asChild>
                    <button
                      ref={trigger}
                      type="button"
                      className="block-menu-trigger"
                      data-block-control
                      style={
                        point
                          ? {
                              position: "fixed",
                              left: point.x,
                              top: point.y,
                              width: 0,
                              height: 0,
                              padding: 0,
                              border: 0,
                              opacity: 0,
                            }
                          : undefined
                      }
                      aria-label={`${t.menu}: ${block.title}`}
                      onPointerDown={(event) => event.stopPropagation()}
                      onClick={(event) => {
                        event.stopPropagation();
                        const host =
                          event.currentTarget.closest<HTMLElement>(
                            "[data-block-menu]",
                          );
                        if (host) {
                          root.current = host;
                          origin.current = event.currentTarget;
                          setHasTable(!!host.querySelector("table"));
                          collect(host);
                        }
                      }}
                    >
                      <MoreHorizontal size={16} aria-hidden="true" />
                    </button>
                  </Menu.Trigger>
                </Tooltip.Trigger>
                <Tooltip.Portal>
                  <Tooltip.Content
                    className="tooltip block-menu-tooltip"
                    sideOffset={6}
                  >
                    {block.what.split("\n")[0]}
                  </Tooltip.Content>
                </Tooltip.Portal>
              </Tooltip.Root>
            </Tooltip.Provider>
          </>
        ),
      })}

      <Menu.Portal>
        <Menu.Content
          className="menu block-menu-content"
          aria-label={`${t.menu}: ${block.title}`}
          align={point ? "start" : align}
          sideOffset={4}
          // F21 (R19 leftover a): the panel flips up or is capped and scrolls
          // inside the visible area — above the fixed phone tab bar too.
          collisionPadding={{ top: 12, right: 12, left: 12, bottom: 12 + fixedBottomBar() }}
          avoidCollisions
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            (origin.current?.isConnected
              ? origin.current
              : trigger.current
            )?.focus();
          }}
        >
          {groups.map((group, index) => (
            <Menu.Group key={index}>
              {index > 0 && <Menu.Separator className="block-menu-separator" />}
              {group.map(({ run: handler, icon: Icon, label, ...rest }) =>
                handler === ai ? (
                  <BlockAIAction key={label} run={() => run(ai)} />
                ) : (
                  <Menu.Item
                    className="menu-item"
                    key={label}
                    disabled={!handler}
                    data-danger={("danger" in rest && rest.danger) || undefined}
                    onSelect={handler ? () => run(() => handler(trigger.current)) : undefined}
                  >
                    {handler && <Icon size={16} aria-hidden="true" />}
                    <span>{label}</span>
                  </Menu.Item>
                ),
              )}
            </Menu.Group>
          ))}
        </Menu.Content>
      </Menu.Portal>
      {panel && active && (
        <BlockMenuPanel
          block={block}
          evidence={evidence}
          period={period}
          mode={panel}
          close={() => setPanel(undefined)}
          detail={destination}
          go={go}
        />
      )}
      {task && active && (
        <Suspense>
          <Task
            title={`${t.taskPrefix} ${block.title} · ${period}`}
            href={detailAddress(address, address, evidence?.filters)}
            close={() => setTask(false)}
          />
        </Suspense>
      )}
      {aiContext && active && experience && (
        <Suspense>
          <BlockAI
            context={aiContext} me={experience.me}
        href={detailAddress(address, address, evidence?.filters)} close={() => setAIContext(undefined)}
          />
        </Suspense>
      )}
    </Menu.Root>
  );
}
/** Height of the fixed phone tab bar that covers the bottom of the viewport (0 elsewhere). */
function fixedBottomBar() {
  if (typeof document === "undefined") return 0;
  const bar = document.querySelector<HTMLElement>(".mobile-tabbar");
  if (!bar || getComputedStyle(bar).position !== "fixed") return 0;
  return Math.ceil(bar.getBoundingClientRect().height);
}
