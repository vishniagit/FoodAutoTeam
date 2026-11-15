import { useEffect, useRef } from "react";
import { animate, useReducedMotion } from "motion/react";
export function AnimatedNumber({
  value,
  format,
}: {
  value: number;
  format: (value: number) => string;
}) {
  const node = useRef<HTMLSpanElement>(null);
  const previous = useRef(value);
  const reduced = useReducedMotion();
  useEffect(() => {
    const from = previous.current;
    previous.current = value;
    if (!node.current || from === value || reduced) return;
    const animation = animate(from, value, {
      duration: 0.18,
      ease: [0.2, 0, 0, 1],
      onUpdate: (next) => {
        if (node.current) node.current.textContent = format(next);
      },
    });
    return () => animation.stop();
  }, [value, format, reduced]);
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
