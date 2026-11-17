import { useScreenActive } from "../experience/address";
import { useMotionDisabled } from "../experience/Motion";
import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import * as Modal from "@radix-ui/react-dialog";
import { X, Copy, Maximize2, Ellipsis, PanelRight } from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "./primitives";
import { Menu, useReturnFocus } from "./overlays";
import { v6 as t } from "../i18n/v6";
import { panelWidth } from "../shell/nav-prefs";
import { usePhoneLayout } from "./usePhoneLayout";
export const PanelPreferences = createContext({
  width: 440,
  save: (width: number) => {
    void width;
  },
});
export function usePhone() {
  return usePhoneLayout();
}
function useOverlay() {
  const [overlay, setOverlay] = useState(
    () =>
      typeof matchMedia === "function" &&
      matchMedia("(max-width: 1279px)").matches,
  );
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const media = matchMedia("(max-width: 1279px)");
    const change = () => setOverlay(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return overlay;
}
/** Shared inspector. Desktop reserves space; compact screens use a modal sheet. */
export function SidePanel({
  open,
  close,
  title,
  description,
  children,
  className = "",
  style,
  icon,
  actions,
  tabs,
  footer,
  href,
  onFullPage,
}: {
  open: boolean;
  close: () => void;
  title: string;
  description: string;
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  icon?: ReactNode;
  actions?: ReactNode;
  tabs?: ReactNode;
  footer?: ReactNode;
  href?: string;
  onFullPage?: () => void;
}) {
  const visible = useScreenActive(),
    overlay = useOverlay(),
    disabled = useMotionDisabled();
  const prefs = useContext(PanelPreferences),
    identity = useId();
  const [dragWidth, setDragWidth] = useState<number | null>(null);
  const width = dragWidth ?? panelWidth(prefs.width);
  const focus = useReturnFocus(open && visible);
  const closer = useRef(close);
  useEffect(() => {
    closer.current = close;
  }, [close]);
  useEffect(() => {
    if (!open || !visible) return;
    window.dispatchEvent(
      new CustomEvent("platform:panel-open", { detail: identity }),
    );
    const other = (event: Event) => {
      if ((event as CustomEvent<string>).detail !== identity) closer.current();
    };
    window.addEventListener("platform:panel-open", other);
    return () => window.removeEventListener("platform:panel-open", other);
  }, [open, visible, identity]);
  useEffect(() => {
    if (!open || !visible || overlay || className === "mobile-navigation")
      return;
    document.documentElement.style.setProperty(
      "--inspector-width",
      `${width}px`,
    );
    return () => {
      document.documentElement.style.removeProperty("--inspector-width");
    };
  }, [open, visible, overlay, width, className]);
  return (
    <Modal.Root
      open={open && visible}
      onOpenChange={(value) => {
        if (!value) close();
      }}
      modal={overlay}
    >
      <Modal.Portal>
        {overlay && <Modal.Overlay className="overlay unified-panel-overlay" />}
        <Modal.Content
          id={
            className === "mobile-navigation" ? "mobile-navigation" : undefined
          }
          data-screen-active={visible}
          data-reduced-motion={disabled}
          className={`shell-side-panel unified-panel ${className}`}
          style={{ ...style, width }}
          onInteractOutside={(event) => {
            if (!overlay) event.preventDefault();
          }}
          {...focus}
        >
          {!overlay && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label={t.resize}
              aria-valuemin={360}
              aria-valuemax={720}
              aria-valuenow={width}
              tabIndex={0}
              className="panel-resize"
              onKeyDown={(event) => {
                if (
                  ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)
                ) {
                  event.preventDefault();
                  prefs.save(
                    event.key === "Home"
                      ? 360
                      : event.key === "End"
                        ? 720
                        : panelWidth(
                            width + (event.key === "ArrowLeft" ? 16 : -16),
                          ),
                  );
                }
              }}
              onPointerDown={(event) => {
                event.currentTarget.setPointerCapture(event.pointerId);
                setDragWidth(width);
              }}
              onPointerMove={(event) => {
                if (event.currentTarget.hasPointerCapture(event.pointerId))
                  setDragWidth(panelWidth(innerWidth - event.clientX));
              }}
              onPointerUp={(event) => {
                if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                  event.currentTarget.releasePointerCapture(event.pointerId);
                  prefs.save(width);
                  setDragWidth(null);
                }
              }}
              onPointerCancel={() => setDragWidth(null)}
            />
          )}
          <header className="unified-panel-header">
            <div className="unified-panel-heading">
              {icon ?? <PanelRight size={20} aria-hidden="true" />}
              <Modal.Title title={title}>{title}</Modal.Title>
            </div>
            <div className="unified-panel-actions">
              {onFullPage && (
                <IconButton label={t.fullPage} onClick={onFullPage}>
                  <Maximize2 size={16} />
                </IconButton>
              )}
              <IconButton
                label={t.copyLink}
                onClick={() => {
                  void navigator.clipboard
                    .writeText(
                      new URL(href || location.href, location.origin).href,
                    )
                    .then(() => toast.success(t.copied))
                    .catch(() => toast.error(t.copyError));
                }}
              >
                <Copy size={16} />
              </IconButton>
              {actions}
              <Menu
                trigger={
                  <IconButton label={t.panelMore}>
                    <Ellipsis size={16} />
                  </IconButton>
                }
                items={[{ label: t.resetWidth, action: () => prefs.save(440) }]}
              />
              <Modal.Close asChild>
                <IconButton label={t.close}>
                  <X size={18} />
                </IconButton>
              </Modal.Close>
            </div>
            <Modal.Description className="muted small">
              {description}
            </Modal.Description>
            {tabs && <div className="unified-panel-tabs">{tabs}</div>}
          </header>
          <div className="unified-panel-body">{children}</div>
          {footer && <footer className="unified-panel-footer">{footer}</footer>}
        </Modal.Content>
      </Modal.Portal>
    </Modal.Root>
  );
}
