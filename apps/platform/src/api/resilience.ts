import { ApiError, NetworkError, retryAfter } from "./result";

/** Transport retries transient failures. Query retries are reserved for snapshot preparation. */
export const transientStatus = (status: number) => [502, 503, 504].includes(status);
export const retryDelay = (attempt: number) =>
  Math.min(8000, 500 * 3 ** attempt) + Math.floor(Math.random() * 200);
export const queryDefaults = {
  staleTime: 60_000,
  retry: (failures: number, error: unknown) =>
    failures < 2 && error instanceof ApiError && error.retryAfterMs !== undefined,
  retryDelay: (attempt: number, error: unknown) =>
    (error instanceof ApiError ? error.retryAfterMs : undefined) ?? retryDelay(attempt),
  refetchOnWindowFocus: (query: { state: { dataUpdatedAt: number; errorUpdatedAt: number } }) =>
    Date.now() - Math.max(query.state.dataUpdatedAt, query.state.errorUpdatedAt) >= 60_000,
  refetchIntervalInBackground: false,
  retryOnMount: false,
  refetchOnMount: (query: { state: { error: unknown } }) => !query.state.error,
} as const;

function pause(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) { reject(signal.reason); return; }
    const abort = () => { clearTimeout(timer); reject(signal?.reason); };
    const timer = setTimeout(() => { signal?.removeEventListener("abort", abort); resolve(); }, ms);
    signal?.addEventListener("abort", abort, { once: true });
  });
}

export async function resilientFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const request = new Request(input, init);
  for (let attempt = 0; ; attempt++) {
    const deadline = new AbortController();
    const timer = request.method === "GET" ? setTimeout(() => deadline.abort(), 25_000) : undefined;
    try {
      const response = await fetch(new Request(request.clone(), {
        signal: AbortSignal.any([request.signal, deadline.signal]),
      }));
      if (request.method !== "GET" || !transientStatus(response.status) || retryAfter(response) !== undefined || attempt === 2)
        return response;
      await response.body?.cancel();
    } catch (error) {
      if (request.signal.aborted || deadline.signal.aborted || !(error instanceof TypeError))
        throw error;
      if (request.method !== "GET" || attempt === 2) throw new NetworkError(error.message, { cause: error });
    } finally {
      clearTimeout(timer);
    }
    await pause(retryDelay(attempt), request.signal);
  }
}
