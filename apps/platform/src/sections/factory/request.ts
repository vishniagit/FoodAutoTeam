import { ApiError } from "../../shell/model";
import { f } from "./copy";

/** Keep the API's useful Russian reason (disabled AI, stale snapshot, field errors). */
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
    failure.message =
      typeof detail === "string"
        ? detail
        : detail &&
            typeof detail === "object" &&
            "message" in detail &&
            typeof detail.message === "string"
          ? detail.message
          : f.failed;
    throw failure;
  }
  return data;
}
