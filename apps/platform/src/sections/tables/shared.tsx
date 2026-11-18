import { TableRows } from "../../ui/TableRows";
import { useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, EmptyState, Skeleton } from "../../ui/primitives";
import { t } from "./copy";

export class Failure extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function response<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const value = await promise;
  if (!value.response.ok || value.data === undefined) {
    const detail =
      value.error && typeof value.error === "object" && "detail" in value.error
        ? value.error.detail
        : null;
    throw new Failure(
      value.response.status,
      value.response.status === 409
        ? t.conflict
        : typeof detail === "string"
          ? detail
          : t.failed,
    );
  }
  return value.data;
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
  if (query.error)
    return (
      <EmptyState
        title={t.failed}
        reason={query.error.message}
        action={<Button onClick={() => void query.refetch()}>{t.retry}</Button>}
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
