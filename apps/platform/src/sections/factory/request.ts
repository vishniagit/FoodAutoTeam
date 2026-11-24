import { ApiError, result as readResponse } from "../../api/result";
import { f } from "./copy";

/** Keep the API's useful Russian reason (disabled AI, stale snapshot, field errors). */
export async function result<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  try {
    return await readResponse(request);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    const { detail } = error;
    error.message =
      typeof detail === "string"
        ? detail
        : detail &&
            typeof detail === "object" &&
            "message" in detail &&
            typeof detail.message === "string"
          ? detail.message
          : f.failed;
    throw error;
  }
}
