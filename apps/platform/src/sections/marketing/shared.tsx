import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import type { ReactNode } from "react";
import { Button, EmptyState, Skeleton } from "../../ui/primitives";
import { m } from "./copy";

export const marketingKey = ["platform", "marketing"] as const;

export async function read<T>(request: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await request;
  if (response.ok && data !== undefined) return data;
  if (typeof error === "object" && error && "detail" in error && typeof error.detail === "string") {
    throw new Error(error.detail);
  }
  throw new Error(response.status === 409 ? m.conflict : m.error);
}

export function useMarketingAction<T, V>(execute: (variables: V) => Promise<T>, done?: (value: T) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: execute,
    onSuccess: (value) => {
      void client.invalidateQueries({ queryKey: marketingKey });
      done?.(value);
    },
    onError: (error) => toast.error(error.message),
  });
}

export function MarketingState({
  loading, error, retry, children,
}: { loading: boolean; error: Error | null; retry: () => unknown; children: ReactNode }) {
  if (loading) return <Skeleton rows={3} />;
  if (error) return <EmptyState title={m.error} reason={error.message} action={<Button onClick={retry}>{m.retry}</Button>} />;
  return children;
}

export async function copyLink(url: string) {
  try {
    await navigator.clipboard.writeText(url);
    toast.success(m.copied);
  } catch {
    toast.error(m.clipboardError);
  }
}
