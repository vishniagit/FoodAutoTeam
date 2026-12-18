import { SidePanel } from "./SidePanel";
import { useScreenActive } from "../experience/address";
import { useMotionDisabled } from "../experience/Motion";
import { msg } from "../i18n/ru";
import { useState, useRef, useEffect, type ReactNode, type RefObject } from "react";
import * as Modal from "@radix-ui/react-dialog";
import * as Pops from "@radix-ui/react-popover";
import * as Menus from "@radix-ui/react-dropdown-menu";
import * as Tab from "@radix-ui/react-tabs";
import { motion } from "motion/react";
import { Command } from "cmdk";
import { Check, X, ArrowRight, Search } from "lucide-react";
import { toast } from "sonner";
import { Button, IconButton, Badge, Checkbox } from "./primitives";
import { copy } from "../lab/content";

function isOpener(target: unknown): target is HTMLElement {
  return (
    target instanceof HTMLElement &&
    target !== document.body &&
    target !== document.documentElement &&
    !target.closest('[role="dialog"],[data-radix-focus-guard]')
  );
}
export function useReturnFocus(open: boolean, returnFocus?: RefObject<HTMLElement | null>) {
  const previous = useRef<HTMLElement | null>(
    isOpener(document.activeElement) ? document.activeElement : null,
  );
  const previousKey = useRef(previous.current?.dataset.focusKey);
  const opened = useRef(false),
    frozen = useRef(false);
  const remember = (target: HTMLElement) => {
    previous.current = target;
    previousKey.current = target.dataset.focusKey;
  };
  if (open && !opened.current) {
    frozen.current = true;
    if (isOpener(document.activeElement)) remember(document.activeElement);
  }
  opened.current = open;
  useEffect(() => {
    const capture = (event: FocusEvent) => {
      const target = event.target;
      if (!frozen.current && isOpener(target)) {
        previous.current = target;
        previousKey.current = target.dataset.focusKey;
      }
    };
    document.addEventListener("focusin", capture);
    return () => document.removeEventListener("focusin", capture);
  }, []);
  return {
    onOpenAutoFocus: (event: Event) => {
      const opener = document.activeElement;
      if (isOpener(returnFocus?.current)) remember(returnFocus.current);
      else if (!previous.current?.isConnected && isOpener(opener)) remember(opener);
      const field = (event.target as HTMLElement).querySelector<HTMLElement>(
        "input,textarea,[cmdk-input]",
      );
      if (field) {
        event.preventDefault();
        field.focus();
      }
    },
    onCloseAutoFocus: (event: Event) => {
      event.preventDefault();
      const target = previous.current?.isConnected
        ? previous.current
        : ((previousKey.current
            ? [
                ...document.querySelectorAll<HTMLElement>("[data-focus-key]"),
              ].find(
                (element) =>
                  element.dataset.focusKey === previousKey.current &&
                  !element.closest("[hidden],[inert]"),
              )
            : null) ?? document.querySelector<HTMLElement>("main"));
      target?.focus();
      frozen.current = false;
    },
  };
}
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  returnFocus,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  title: string;
  description: string;
  children: ReactNode;
  returnFocus?: RefObject<HTMLElement | null>;
}) {
  const visible = useScreenActive();
  const focus = useReturnFocus(open && visible, returnFocus);
  const disabled = useMotionDisabled();
  return (
    <Modal.Root open={open && visible} onOpenChange={onOpenChange}>
      <Modal.Portal>
        <Modal.Overlay className="overlay" />
        <Modal.Content
          className="dialog"
          data-screen-active={visible}
          {...focus}
          asChild
        >
          <motion.div
            initial={disabled ? false : { opacity: 0, scale: 0.98 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: disabled ? 0 : 0.16, ease: [0.2, 0, 0, 1] }}
          >
            <div className="row-between">
              <Modal.Title>{title}</Modal.Title>
              <Modal.Close asChild>
                <IconButton label={copy.close}>
                  <X size={18} />
                </IconButton>
              </Modal.Close>
            </div>
            <Modal.Description className="muted">
              {description}
            </Modal.Description>
            {children}
          </motion.div>
        </Modal.Content>
      </Modal.Portal>
    </Modal.Root>
  );
}
export function Inspector({
  open,
  onOpenChange,
  title,
  children,
  ...props
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  title: string;
  children: ReactNode;
  href?: string;
  onFullPage?: () => void;
  footer?: ReactNode;
  tabs?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <SidePanel
      open={open}
      close={() => onOpenChange(false)}
      title={title}
      description={msg("detali_vybrannoi_zapisi")}
      className="object-inspector inspector"
      {...props}
    >
      {children}
    </SidePanel>
  );
}
export function Popover({
  trigger,
  title,
  children,
  contentClassName = "",
}: {
  trigger: ReactNode;
  title: string;
  children: ReactNode;
  contentClassName?: string;
}) {
  return (
    <Pops.Root>
      <Pops.Trigger asChild>{trigger}</Pops.Trigger>
      <Pops.Portal>
        <Pops.Content
          className={`popover ${contentClassName}`}
          sideOffset={6}
          aria-label={title}
        >
          <strong>{title}</strong>
          {children}
          <Pops.Close asChild>
            <Button variant="ghost">{msg("gotovo")}</Button>
          </Pops.Close>
        </Pops.Content>
      </Pops.Portal>
    </Pops.Root>
  );
}
export function Menu({
  trigger,
  items,
  modal = true,
  contentClassName = "",
}: {
  trigger: ReactNode;
  modal?: boolean;
  contentClassName?: string;
  items: {
    id?: string;
    label: string;
    action: () => void;
    disabled?: boolean;
    danger?: boolean;
  }[];
}) {
  const [open, setOpen] = useState(false);
  const triggerElement = useRef<HTMLButtonElement>(null);
  const detached = useRef(false);
  useEffect(() => {
    const anchor = triggerElement.current;
    if (!open || !anchor || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) return;
      detached.current = true;
      setOpen(false);
    });
    observer.observe(anchor);
    return () => observer.disconnect();
  }, [open]);
  return (
    <Menus.Root modal={modal} open={open} onOpenChange={setOpen}>
      <Menus.Trigger asChild ref={triggerElement}>{trigger}</Menus.Trigger>
      <Menus.Portal>
        <Menus.Content
          className={`menu ${contentClassName}`}
          sideOffset={6}
          onCloseAutoFocus={(event) => {
            if (!detached.current) return;
            event.preventDefault();
            detached.current = false;
          }}
        >
          {items.map((i) => (
            <Menus.Item
              className="menu-item"
              key={i.id ?? i.label}
              disabled={i.disabled}
              data-danger={i.danger || undefined}
              onSelect={i.action}
            >
              {i.label}
            </Menus.Item>
          ))}
        </Menus.Content>
      </Menus.Portal>
    </Menus.Root>
  );
}
export function Tabs({
  value,
  onChange,
  items,
  label = msg("predstavlenie"),
  afterList,
  layout,
}: {
  value: string;
  onChange: (v: string) => void;
  items: { value: string; label: string; icon?: ReactNode; content?: ReactNode }[];
  label?: string;
  afterList?: ReactNode;
  layout?: "grid";
}) {
  return (
    <Tab.Root value={value} onValueChange={onChange}>
      <Tab.List
        className={`tabs${layout === "grid" ? " tabs-grid segmented" : items.length <= 4 ? " segmented" : ""}`}
        aria-label={label}
      >
        {items.map((i) => (
          <Tab.Trigger className="tab" key={i.value} value={i.value}>
            {i.icon}
            {i.label}
          </Tab.Trigger>
        ))}
      </Tab.List>
      {afterList}
      {items.map((i) => (
        <Tab.Content
          key={i.value}
          value={i.value}
          tabIndex={i.content == null ? -1 : 0}
        >
          {i.content}
        </Tab.Content>
      ))}
    </Tab.Root>
  );
}
export type CommandItem = {
  id: string;
  label: string;
  group: string;
  shortcut?: string;
  action: () => void;
};
export function CommandPalette({
  open,
  onOpenChange,
  items,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  items: CommandItem[];
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={copy.search}
      description={msg("tovary_zadachi_otchety_i_komandy")}
    >
      <Command label={copy.search}>
        <div className="command-search">
          <Search size={18} />
          <Command.Input
            autoFocus
            placeholder={msg("chto_hotite_naiti")}
            aria-label={copy.search}
          />
        </div>
        <Command.List>
          <Command.Empty>
            {msg("nichego_ne_naideno_izmenite_zapros")}
          </Command.Empty>
          {[...new Set(items.map((i) => i.group))].map((group) => (
            <Command.Group heading={group} key={group}>
              {items
                .filter((i) => i.group === group)
                .map((i) => (
                  <Command.Item
                    key={i.id}
                    value={`${i.label} ${i.id}`}
                    onSelect={() => {
                      i.action();
                      onOpenChange(false);
                    }}
                  >
                    {i.label}
                    {i.shortcut && <kbd>{i.shortcut}</kbd>}
                  </Command.Item>
                ))}
            </Command.Group>
          ))}
        </Command.List>
      </Command>
    </Dialog>
  );
}
export function Combobox({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Pops.Root open={open} onOpenChange={setOpen}>
      <Pops.Trigger asChild>
        <Button
          aria-label={value ? `${label}: ${value}` : label}
          aria-expanded={open}
        >
          {value || label}
        </Button>
      </Pops.Trigger>
      <Pops.Portal>
        <Pops.Content className="popover">
          <Command label={label}>
            <Command.Input aria-label={label} placeholder={msg("poisk")} />
            <Command.List>
              <Command.Empty>{msg("nichego_ne_naideno")}</Command.Empty>
              {options.map((o) => (
                <Command.Item
                  key={o}
                  onSelect={() => {
                    onChange(o);
                    setOpen(false);
                  }}
                >
                  {o}
                  {o === value && <Check size={14} />}
                </Command.Item>
              ))}
            </Command.List>
          </Command>
        </Pops.Content>
      </Pops.Portal>
    </Pops.Root>
  );
}
export function ActionPreview({
  title,
  before,
  after,
  onComplete,
}: {
  title: string;
  before: ReactNode;
  after: ReactNode;
  onComplete?: () => void;
}) {
  const [approved, setApproved] = useState(false);
  const [done, setDone] = useState(false);
  return (
    <section
      className="action-preview"
      aria-label={msg("predprosmotr_deistviya")}
    >
      <div className="row-between">
        <h3>{title}</h3>
        <Badge tone={done ? "success" : "warning"}>
          {done ? msg("provereno_v_makete") : msg("suhoi_progon")}
        </Badge>
      </div>
      <div className="before-after">
        <div>
          <small>{msg("bylo")}</small>
          <strong>{before}</strong>
        </div>
        <ArrowRight size={20} />
        <div>
          <small>{msg("stanet")}</small>
          <strong>{after}</strong>
        </div>
      </div>
      <p className="muted small">{copy.previewNotice}</p>
      <label className="check-label">
        <Checkbox
          label={msg("izmeneniya_provereny")}
          checked={approved}
          onChange={setApproved}
        />
        {msg("izmeneniya_provereny")}
      </label>
      <Button
        variant="primary"
        disabled={!approved || done}
        onClick={() => {
          setDone(true);
          toast.success(msg("suhoi_progon_zavershen"));
          onComplete?.();
        }}
      >
        {done ? msg("rezultat_proveren_maket") : msg("podtverdit_suhoi_progon")}
      </Button>
      {done && (
        <p role="status">
          {msg("predprosmotr_podtverzhdeno_vypolneno_v_makete_provereno_")}
        </p>
      )}
    </section>
  );
}
