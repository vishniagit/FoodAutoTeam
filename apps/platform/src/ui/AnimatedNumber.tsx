import { useMotionDisabled } from "../experience/Motion";
import { createContext, useContext, useLayoutEffect, useRef } from "react";
import { animate, useReducedMotion } from "motion/react";
export const KpiNumberScope = createContext(false);
export function AnimatedNumber({
  value,
  format,
  scope = "all",
}: {
  value: number;
  format: (value: number) => string;
  scope?: "all" | "kpi";
}) {
  const insideKpi = useContext(KpiNumberScope);
  const animated = scope === "all" || insideKpi;
  const node = useRef<HTMLSpanElement>(null);
  const previous = useRef(0);
  const reduced = useReducedMotion();
  const disabled = useMotionDisabled();
  useLayoutEffect(() => {
    const from = previous.current;
    previous.current = value;
    if (!node.current) return;
    if (from === value || reduced || disabled || !animated) {
      node.current.textContent = format(value);
      return;
    }
    node.current.textContent = format(from);
    const animation = animate(from, value, {
      duration: 0.18,
      ease: [0.2, 0, 0, 1],
      onComplete: () => {
        if (node.current) node.current.textContent = format(value);
      },
      onUpdate: (next) => {
        if (node.current) node.current.textContent = format(next);
      },
    });
    return () => animation.stop();
  }, [value, format, reduced, disabled, animated]);
  if (!animated) return <>{format(value)}</>;
  return (
    <span className="animated-number">
      <span className="sr-only">{format(value)}</span>
      <span className="number-measure" aria-hidden="true">
        {format(value)}
      </span>
      <span className="number-ink" ref={node} aria-hidden="true">
        {format(value)}
      </span>
    </span>
  );
}
