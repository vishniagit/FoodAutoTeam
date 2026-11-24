import { isCancelledError } from "@tanstack/react-query";
import { ApiError, NetworkError, RequestTimeoutError } from "../api/result";
import { p12 } from "../i18n/p12";
import { shell as t } from "../i18n/shell";
import { SlowRequest } from "../shell/SlowRequest";
import { Button, EmptyState } from "./primitives";

export function isRequestCancellation(error: unknown) {
  return isCancelledError(error) ||
    (typeof error === "object" && error !== null && "name" in error && error.name === "AbortError");
}

export function canRetry(error: unknown) {
  return !isRequestCancellation(error) &&
    !(error instanceof ApiError && [400, 401, 403, 404, 422].includes(error.status));
}

export function failure(error: unknown): string {
  if (isRequestCancellation(error)) return "";
  if (error instanceof RequestTimeoutError) return t.requestTimeout;
  if (error instanceof NetworkError) return t.networkError;
  if (!(error instanceof ApiError)) return t.failed;
  if (error.status === 403) {
    if (error.detail === "API-ключи не привязаны к вашей организации.")
      return t.marketplaceAccountsUnlinked;
    if (typeof error.detail === "string" && /[а-яё]/iu.test(error.detail) &&
        /^[\p{L}\p{N}][\p{L}\p{N} .,«»()№:–—-]{0,239}$/u.test(error.detail))
      return `${t.accessDenied}. ${error.detail}`;
    return t.accessDenied;
  }
  if (error.status === 404) return t.notFound;
  if (error.status === 409) return p12.conflict;
  if ([400, 422].includes(error.status)) return p12.invalid;
  if (error.retryAfterMs !== undefined) return t.preparationDelayed;
  return error.status >= 500 ? t.serverError : t.failed;
}

export type RequestQuery = {
  isPending: boolean;
  fetchStatus?: "fetching" | "paused" | "idle";
  error: unknown;
  failureReason?: unknown;
  data?: unknown;
  refetch: () => unknown;
};

export function QueryState(props: { query: RequestQuery } | { pending: boolean; error: unknown; retry: () => void }) {
  const query = "query" in props ? props.query : undefined;
  const pending = "pending" in props ? props.pending : props.query.isPending;
  const error = ("error" in props ? props.error : props.query.error) ??
    (query?.fetchStatus === "paused" && pending ? new NetworkError() : null);
  const retry = "retry" in props ? props.retry : () => void props.query.refetch();
  const data = query?.data as { refreshing?: boolean; computed_at?: string | null } | undefined;
  const preparing = !error && query?.failureReason instanceof ApiError && query.failureReason.retryAfterMs !== undefined;
  const snapshotTime = data?.computed_at;
  if (isRequestCancellation(error)) return null;
  if (preparing || !error && data?.refreshing)
    return <p role="status" className="muted">{t.preparingData}{snapshotTime && <> · {t.snapshotTime} <time dateTime={snapshotTime}>
      {new Date(snapshotTime).toLocaleString("ru-RU")}
    </time></>}</p>;
  if (pending && !error) return <SlowRequest retry={retry} />;
  if (!error) return snapshotTime ? <p className="muted small">{t.snapshotTime} <time dateTime={snapshotTime}>
    {new Date(snapshotTime).toLocaleString("ru-RU")}
  </time></p> : null;
  return <EmptyState title={t.failed} reason={failure(error)}
    action={canRetry(error) ? <Button onClick={retry}>{t.retry}</Button> : undefined} />;
}
