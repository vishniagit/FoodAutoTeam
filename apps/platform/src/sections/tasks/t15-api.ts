import { ApiError } from "../../shell/model";
export class TaskError extends ApiError {
  constructor(status: number, message: string) {
    super(status);
    this.message = message;
  }
}
export async function taskResult<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok || data === undefined) {
    const detail =
      error && typeof error === "object" && "detail" in error
        ? error.detail
        : undefined;
    throw new TaskError(
      response.status,
      typeof detail === "string" ? detail : String(response.status),
    );
  }
  return data;
}
