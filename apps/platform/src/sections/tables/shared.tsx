import { TableRows } from "../../ui/TableRows";
import { useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, EmptyState, Skeleton } from "../../ui/primitives";
import { t } from "./copy";
import { ApiError, result } from "../../api/result";
import { canRetry, failure } from "../../ui/RequestState";

export class Failure extends ApiError {
  constructor(
    status: number,
    message: string,
    detail?: unknown,
    retryAfterMs?: number,
  ) {
    super(status, detail, retryAfterMs);
    this.message = message;
  }
}
export async function response<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  try {
    return await result(promise);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    const { status, detail, retryAfterMs } = error;
    throw new Failure(status, status === 409 ? t.conflict : detailMessage(error), detail, retryAfterMs);
  }
}
/** Readable text of an API error: a plain detail or a structured `{message}` (conflicts). */
export function detailMessage(error: unknown): string {
  const detail =
    error && typeof error === "object" && "detail" in error
      ? (error as { detail: unknown }).detail
      : null;
  if (typeof detail === "string") return detail;
  if (
    detail &&
    typeof detail === "object" &&
    "message" in detail &&
    typeof detail.message === "string"
  )
    return detail.message;
  return t.failed;
}
export function State({
  query,
}: {
  query: { isPending: boolean; error: Error | null; refetch: () => unknown };
}) {
  if (query.isPending) return <Skeleton rows={4} />;
  const message = query.error instanceof Failure && query.error.status === 409
    ? query.error.message : query.error && failure(query.error);
  if (message)
    return (
      <EmptyState
        title={t.failed}
        reason={message}
        action={canRetry(query.error) ? <Button onClick={() => void query.refetch()}>{t.retry}</Button> : undefined}
      />
    );
  return null;
}
export function useAction(key: readonly string[]) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run<T>(fn: () => Promise<T>, done?: (value: T) => void) {
    setBusy(true);
    setError("");
    try {
      const value = await fn();
      done?.(value);
      await client.invalidateQueries({ queryKey: key });
      return value;
    } catch (e) {
      const message = e instanceof Error ? e.message : t.failed;
      setError(message);
      toast.error(message);
      if (e instanceof Failure && e.status === 409)
        await client.invalidateQueries({ queryKey: key });
    } finally {
      setBusy(false);
    }
  }
  return { run, busy, error };
}
export function Data({
  tableId,
  caption,
  headings,
  children,
  columnIds,
}: {
  tableId: string;
  caption: string;
  headings: string[];
  children: ReactNode;
  columnIds?: string[];
}) {
  return (
    <TableRows
      tableId={tableId}
      caption={caption}
      headings={headings}
      columnIds={columnIds}
    >
      {children}
    </TableRows>
  );
}
