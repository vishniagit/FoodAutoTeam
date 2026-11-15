import { useEffect, useRef, useState, type ReactNode } from "react";
import { Skeleton } from "../ui/primitives";
/** Heavy lab specimens mount near the viewport; their measured footprint is reserved. */
export function DeferredSample({
  name,
  children,
}: {
  name: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setReady(true);
          observer.disconnect();
        }
      },
      { rootMargin: "200px" },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return (
    <div className={`deferred-sample deferred-${name.toLowerCase()}`} ref={ref}>
      {ready ? children : <Skeleton rows={name === "Grid" ? 8 : 5} />}
    </div>
  );
}
