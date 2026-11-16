import { useEffect, useState } from "react";
import { Button, Skeleton } from "../ui/primitives";
import { resilience as t } from "../i18n/resilience";
import { useIsFetching } from "@tanstack/react-query";

export function SlowRequest({ retry, noticeOnly = false }: { retry?: () => void; noticeOnly?: boolean }) {
  const [stage, setStage] = useState(0);
  useEffect(() => {
    const slow = setTimeout(() => setStage(1), 3000);
    const timeout = setTimeout(() => setStage(2), 15_000);
    return () => { clearTimeout(slow); clearTimeout(timeout); };
  }, []);
  if (noticeOnly && !stage) return null;
  return <div role="status" aria-live="polite">
    <Skeleton rows={5} />
    {stage > 0 && <p className="muted">{stage === 1 ? t.preparing : t.slow}</p>}
    {stage === 2 && <Button onClick={retry ?? (() => location.reload())}>{t.retry}</Button>}
  </div>;
}

/** Covers sections with their own loading UI, without changing their layouts. */
export function SectionRequestNotice({ section }: { section: string }) {
  const keys = section === "home" ? ["myday", "health", "insights"] : [section];
  const pending = useIsFetching({ predicate: query =>
    query.queryKey[0] === "platform" && keys.includes(String(query.queryKey[1])) &&
    query.state.data === undefined && query.isActive(),
  });
  return pending ? <SlowRequest noticeOnly/> : null;
}
