import { useRef, useState, type ReactNode } from "react";
import { ApiError } from "../shell/model";
import { p24 as t } from "../i18n/p24";
import { Button } from "./primitives";
import { Dialog } from "./overlays";
import "./interaction.css";
export type BulkResult = {
  ok: string[];
  failed: { id: string; reason: string }[];
};
export async function runBulk<T extends { id: string }>(
  items: T[],
  run: (item: T) => Promise<unknown>,
  progress: (done: number) => void = () => {},
) {
  const result: BulkResult = { ok: [], failed: [] };
  for (const item of items) {
    try {
      await run(item);
      result.ok.push(item.id);
    } catch (e) {
      result.failed.push({
        id: item.id,
        reason:
          e instanceof ApiError
            ? e.status === 409
              ? t.conflict
              : e.status === 403
                ? t.denied
                : t.failed
            : e instanceof Error
              ? e.message
              : t.failed,
      });
    }
    progress(result.ok.length + result.failed.length);
  }
  return result;
}
export function BulkBar({
  count,
  clear,
  children,
  busy = false,
}: {
  count: number;
  clear: () => void;
  children: ReactNode;
  busy?: boolean;
}) {
  if (!count) return null;
  return (
    <aside className="p24-bulk" aria-label={t.selection} aria-busy={busy}>
      <strong>{t.selected(count)}</strong>
      <div className="row p24-wrap">
        {children}
        <Button disabled={busy} onClick={clear}>
          {t.clear}
        </Button>
      </div>
    </aside>
  );
}
export function BulkConfirm<T extends { id: string }>({
  open,
  close,
  items,
  label,
  fields,
  run,
  done,
}: {
  open: boolean;
  close: () => void;
  items: T[];
  label: string;
  fields?: ReactNode;
  run: (item: T) => Promise<unknown>;
  done?: (result: BulkResult) => unknown;
}) {
  const [progress, setProgress] = useState(0),
    [busy, setBusy] = useState(false),
    [result, setResult] = useState<BulkResult>();
  const guard = useRef(false);
  const total = useRef(0);
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v && !busy) {
          setResult(undefined);
          setProgress(0);
          close();
        }
      }}
      title={label}
      description={t.selected(busy || result ? total.current : items.length)}
    >
      <fieldset disabled={busy || !!result}>{fields}</fieldset>
      {busy && !result && (
        <p role="status">{t.progress(progress, total.current)}</p>
      )}
      {result && (
        <div role="status">
          <strong>{t.result(result.ok.length, result.failed.length)}</strong>
          {result.failed.length > 0 && (
            <ul>
              {result.failed.map((e) => (
                <li key={e.id}>
                  {e.id}: {e.reason}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <Button
        disabled={busy || !!result || !items.length}
        onClick={() => {
          if (guard.current) return;
          guard.current = true;
          total.current = items.length;
          setBusy(true);
          const snapshot = [...items];
          void runBulk(snapshot, run, setProgress)
            .then(async (r) => {
              setResult(r);
              await done?.(r);
            })
            .finally(() => {
              guard.current = false;
              setBusy(false);
            });
        }}
      >
        {t.confirm}
      </Button>
    </Dialog>
  );
}
export function rangeSelection(
  ids: string[],
  selected: string[],
  id: string,
  checked: boolean,
  anchor: string | undefined,
  shift: boolean,
) {
  const a = anchor ? ids.indexOf(anchor) : -1,
    b = ids.indexOf(id);
  const range =
    shift && a >= 0 && b >= 0
      ? ids.slice(Math.min(a, b), Math.max(a, b) + 1)
      : [id];
  const next = new Set(selected);
  for (const key of range) {
    if (checked) next.add(key);
    else next.delete(key);
  }
  return [...next];
}
