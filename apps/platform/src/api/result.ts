const maxRetryAfter = 10_000;

export function retryAfter(response: Response): number | undefined {
  if (response.status !== 503 && response.status !== 202) return;
  const header = response.headers.get("Retry-After")?.trim();
  if (!header) return;
  const delay = /^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now();
  if (Number.isFinite(delay)) return Math.min(maxRetryAfter, Math.max(0, delay));
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail?: unknown,
    public retryAfterMs?: number,
  ) {
    super(String(status));
  }

  get snapshotPreparing() {
    return this.status === 202 && this.retryAfterMs !== undefined;
  }
}

export class NetworkError extends Error {}
export class RequestTimeoutError extends Error {}

export async function result<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  const retryAfterMs = retryAfter(response);
  if (!response.ok || data === undefined || response.status === 202 && retryAfterMs !== undefined) {
    const detail = error && typeof error === "object" && "detail" in error ? error.detail : undefined;
    throw new ApiError(response.status, detail, retryAfterMs);
  }
  return data;
}
