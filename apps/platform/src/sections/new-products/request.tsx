import { ApiError } from "../../shell/model";
import { Button, Skeleton } from "../../ui/primitives";
import { t } from "./copy";
export async function result<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok || data === undefined) {
    const detail =
      error && typeof error === "object" && "detail" in error
        ? error.detail
        : null;
    const failure = new ApiError(response.status);
    if (detail && typeof detail === "object" && !Array.isArray(detail) && "reasons" in detail && Array.isArray(detail.reasons)) {
      failure.message = detail.reasons.map(String).join(" · ");
      throw failure;
    }
    failure.message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((v) =>
                typeof v === "string" ? v : typeof v === "object" && v && "msg" in v
                  ? String(v.msg)
                  : t.failed,
              )
              .join("; ")
          : t.failed;
    throw failure;
  }
  return data;
}
export function State({
  pending,
  error,
  retry,
}: {
  pending: boolean;
  error: unknown;
  retry: () => void;
}) {
  if (pending) return <Skeleton rows={3} />;
  if (!error) return null;
  return (
    <div role="alert">
      <p>{error instanceof Error ? error.message : t.failed}</p>
      <Button onClick={retry}>{t.refresh}</Button>
    </div>
  );
}
