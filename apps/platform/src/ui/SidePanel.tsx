import { useScreenActive } from "../experience/address";
import {
  useEffect,
  useState,
  useRef,
  type CSSProperties,
  type ReactNode,
} from "react";
import * as Modal from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { IconButton } from "./primitives";
import { mobileCopy as t } from "../i18n/mobile";

export function usePhone() {
  const [phone, setPhone] = useState(
    () => matchMedia("(max-width: 768px)").matches,
  );
  useEffect(() => {
    const media = matchMedia("(max-width: 768px)");
    const sync = () => setPhone(media.matches);
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  return phone;
}

/** Desktop panels leave the workspace accessible; phone sheets trap focus. */
export function SidePanel({
  open,
  close,
  title,
  description,
  children,
  className = "",
  style,
}: {
  open: boolean;
  close: () => void;
  title: string;
  description: string;
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
}) {
  const visible = useScreenActive();
  const phone = usePhone();
  const previous = useRef<HTMLElement | null>(null);
  return (
    <Modal.Root
      open={open && visible}
      onOpenChange={(value) => {
        if (!value) close();
      }}
      modal={phone}
    >
      <Modal.Portal>
        {phone && <Modal.Overlay className="overlay" />}
        <Modal.Content
          data-screen-active={visible}
          className={`shell-side-panel ${className}`}
          style={style}
          onInteractOutside={(event) => {
            if (!phone) event.preventDefault();
          }}
          onOpenAutoFocus={() => {
            previous.current =
              document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            previous.current?.focus();
          }}
        >
          <div className="row-between panel-heading">
            <Modal.Title>{title}</Modal.Title>
            <Modal.Close asChild>
              <IconButton label={t.close}>
                <X size={20} />
              </IconButton>
            </Modal.Close>
          </div>
          <Modal.Description className="muted small">
            {description}
          </Modal.Description>
          {children}
        </Modal.Content>
      </Modal.Portal>
    </Modal.Root>
  );
}
