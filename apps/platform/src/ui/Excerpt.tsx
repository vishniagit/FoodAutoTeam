import { useId, useLayoutEffect, useRef, useState } from "react";
import { Button } from "./primitives";
import "./excerpt.css";

export function Excerpt({ text, expand, collapse }: { text: string; expand: string; collapse: string }) {
  const id = useId();
  const copy = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  useLayoutEffect(() => {
    const node = copy.current;
    if (!node) return;
    const measure = () => {
      if (!node.clientWidth) return;
      const lineHeight = parseFloat(getComputedStyle(node).lineHeight);
      setClipped(node.scrollHeight > 2 * lineHeight + 1);
    };
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(measure);
    observer?.observe(node);
    measure();
    return () => observer?.disconnect();
  }, [text]);
  return <>
    <p className="text-excerpt" id={id} ref={copy} data-expanded={expanded}>{text}</p>
    {(clipped || expanded) && <Button variant="ghost" aria-controls={id} aria-expanded={expanded}
      onClick={() => setExpanded(value => !value)}>
      {expanded ? collapse : expand}
    </Button>}
  </>;
}
