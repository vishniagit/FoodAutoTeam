import {
  cloneElement,
  Fragment,
  useRef,
  useState,
  type HTMLAttributes,
  type ReactElement,
} from "react";
import * as Menu from "@radix-ui/react-dropdown-menu";
import { ChevronRight, MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "./primitives";
import { Dialog } from "./overlays";
import { Button } from "./primitives";
import { p24 as t } from "../i18n/p24";
import "./interaction.css";
import { editingTarget } from "./useShortcuts";

export type ContextAction = {
  id: string;
  label: string;
  run: () => unknown;
  disabled?: boolean;
  danger?: boolean;
  confirm?: boolean;
};
export function ContextMenuButton({ label = t.actions }: { label?: string }) {
  return (
    <Menu.Trigger asChild>
      <IconButton label={label} type="button" className="p24-menu-button">
        <MoreHorizontal size={16} />
      </IconButton>
    </Menu.Trigger>
  );
}
/** Root adds no DOM wrapper, so rows remain valid table/list children. */
export function ContextMenu({
  children,
  actions,
  label,
  open: controlled,
  onOpenChange,
}: {
  children: ReactElement<HTMLAttributes<HTMLElement>>;
  actions: ContextAction[];
  label: string;
  open?: boolean;
  onOpenChange?: (value: boolean) => void;
}) {
  const [internal, setInternal] = useState(false),
    [confirm, setConfirm] = useState<ContextAction>();
  const open = controlled ?? internal;
  const setOpen = (value: boolean) => {
    setInternal(value);
    onOpenChange?.(value);
  };
  const origin = useRef<HTMLElement | null>(null);
  function show(target: HTMLElement) {
    origin.current = target;
    setOpen(true);
  }
  function run(action: ContextAction) {
    if (action.confirm) setConfirm(action);
    else
      Promise.resolve()
        .then(action.run)
        .catch(() => toast.error(t.failed));
  }
  return (
    <Menu.Root open={open} onOpenChange={setOpen} modal={false}>
      {cloneElement(children, {
        tabIndex: children.props.tabIndex ?? 0,
        "aria-label": children.props["aria-label"] ?? label,
        onContextMenu: (e) => {
          children.props.onContextMenu?.(e);
          if (!e.defaultPrevented && !e.shiftKey && !window.getSelection()?.toString().trim() && !editingTarget(e.target)) {
            e.preventDefault();
            e.stopPropagation();
            show(e.currentTarget);
          }
        },
        onKeyDown: (e) => {
          children.props.onKeyDown?.(e);
          if (
            (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) &&
            !editingTarget(e.target)
          ) {
            e.preventDefault();
            e.stopPropagation();
            show(e.currentTarget);
          }
          if (
            !e.defaultPrevented &&
            !e.ctrlKey &&
            !e.metaKey &&
            !e.altKey &&
            !e.nativeEvent.isComposing &&
            !editingTarget(e.target)
          ) {
            const id = (
              {
                e: "edit",
                a: "assign",
                s: "status",
                ...(!children.props.onKeyDown && e.currentTarget === e.target
                  ? { Enter: "open" }
                  : {}),
              } as Record<string, string>
            )[e.key];
            const action = id
              ? actions.find((a) => a.id === id && !a.disabled)
              : undefined;
            if (action) {
              e.preventDefault();
              e.stopPropagation();
              run(action);
            }
          }
        },
      })}
      <Menu.Portal>
        <Menu.Content
          className="menu p24-context"
          sideOffset={4}
          aria-label={`${t.actions}: ${label}`}
          onCloseAutoFocus={(e) => {
            if (origin.current?.isConnected) {
              e.preventDefault();
              origin.current.focus();
            }
          }}
        >
          {actions.map((action, index) => (
            <Fragment key={action.id}>
              {index > 0 && action.danger && !actions[index - 1].danger && (
                <Menu.Separator className="menu-separator" />
              )}
              <Menu.Item
                className="menu-item"
                key={action.id}
                disabled={action.disabled}
                data-danger={action.danger || undefined}
                onSelect={() => run(action)}
              >
                {action.label}
                {action.id === "open" && (
                  <ChevronRight size={16} aria-hidden="true" />
                )}
              </Menu.Item>
            </Fragment>
          ))}
        </Menu.Content>
      </Menu.Portal>
      <Dialog
        open={!!confirm}
        onOpenChange={(v) => {
          if (!v) setConfirm(undefined);
        }}
        title={t.confirmTitle}
        description={`${confirm?.label ?? ""} · ${label}. ${t.irreversible}`}
      >
        <Button
          variant="danger"
          onClick={() => {
            if (confirm)
              Promise.resolve()
                .then(confirm.run)
                .catch(() => toast.error(t.failed));
            setConfirm(undefined);
          }}
        >
          {t.confirm}
        </Button>
      </Dialog>
    </Menu.Root>
  );
}
export function objectActions({
  open,
  tab,
  preview,
  edit,
  assign,
  status,
  task,
  href,
  code,
  export: download,
  remove,
}: {
  open?: () => unknown;
  tab?: () => unknown;
  preview?: () => unknown;
  edit?: () => unknown;
  assign?: () => unknown;
  status?: () => unknown;
  task?: () => unknown;
  href?: string;
  code?: string;
  export?: () => unknown;
  remove?: () => unknown;
}): ContextAction[] {
  return [
    ...(open
      ? [
          { id: "open", label: t.open, run: open },
          ...(tab || href
            ? [
                {
                  id: "tab",
                  label: t.tab,
                  run:
                    tab ??
                    (() =>
                      window.open(
                        new URL(href!, location.origin).href,
                        "_blank",
                        "noopener",
                      )),
                },
              ]
            : []),
        ]
      : []),
    ...(preview ? [{ id: "preview", label: t.preview, run: preview }] : []),
    ...(edit ? [{ id: "edit", label: t.edit, run: edit }] : []),
    ...(assign ? [{ id: "assign", label: t.assign, run: assign }] : []),
    ...(status ? [{ id: "status", label: t.status, run: status }] : []),
    ...(task ? [{ id: "task", label: t.task, run: task }] : []),
    ...(href
      ? [
          {
            id: "link",
            label: t.copyLink,
            run: async () => {
              await navigator.clipboard.writeText(
                new URL(href, location.origin).href,
              );
              toast.success(t.copied);
            },
          },
        ]
      : []),
    ...(code
      ? [
          {
            id: "code",
            label: t.copyCode,
            run: async () => {
              await navigator.clipboard.writeText(code);
              toast.success(t.copied);
            },
          },
        ]
      : []),
    ...(download ? [{ id: "export", label: t.export, run: download }] : []),
    ...(remove
      ? [
          {
            id: "remove",
            label: t.remove,
            run: remove,
            danger: true,
            confirm: true,
          },
        ]
      : []),
  ];
}
