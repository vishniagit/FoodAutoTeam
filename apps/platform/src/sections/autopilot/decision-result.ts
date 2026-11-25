import { ApiError } from "../../shell/model";
import { f3 } from "./f3-copy";
export class DecisionError extends ApiError {
  constructor(status: number, message: string) {
    super(status);
    this.message = message;
  }
}
export async function decisionResult<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const value = await request;
  if (value.response.ok && value.data !== undefined) return value.data;
  let message: string = f3.failed;
  try {
    const body = (value.error ?? (value.response.bodyUsed ? {} : await value.response.clone().json().catch(() => ({})))) as { detail?: unknown };
    if (typeof body.detail === "string") message = body.detail;
    else if (
      body.detail &&
      typeof body.detail === "object" &&
      !Array.isArray(body.detail)
    ) {
      const detail = body.detail as { message?: unknown; errors?: unknown };
      if (typeof detail.message === "string") message = detail.message;
      if (Array.isArray(detail.errors))
        message +=
          ": " + detail.errors.filter((v) => typeof v === "string").join("; ");
    }
  } catch {
    /* A transport/proxy error has no domain message. */
  }
  throw new DecisionError(value.response.status, message);
}
