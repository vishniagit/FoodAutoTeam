import { useEffect, useRef, type ReactNode } from "react";

/**
 * V25: «К содержимому» is visible only while it has keyboard focus. Activation
 * moves focus to the main area (no hash change for the router); a click or tap
 * anywhere else takes focus away from it, so it never stays on screen after the
 * person moved on. It is fixed-positioned, so showing it shifts no layout.
 */
export function SkipLink({ children, target = "content" }: { children: ReactNode; target?: string }) {
  const link = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    const away = (event: Event) => {
      const element = link.current;
      if (element && document.activeElement === element && event.target !== element) element.blur();
    };
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("click", away, true);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("click", away, true);
    };
  }, []);
  return (
    <a
      ref={link}
      className="skip-link"
      href={`#${target}`}
      onClick={(event) => {
        event.preventDefault();
        const main = document.getElementById(target);
        event.currentTarget.blur();
        main?.focus();
      }}
    >
      {children}
    </a>
  );
}
