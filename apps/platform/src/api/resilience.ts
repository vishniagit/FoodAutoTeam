import { ApiError, NetworkError, RequestTimeoutError, retryAfter } from "./result";

/** Transport retries transient failures. Query retries are reserved for snapshot preparation. */
export const transientStatus = (status: number) => [502, 503, 504].includes(status);
export const retryDelay = (attempt: number) =>
  Math.min(8000, 500 * 3 ** attempt) + Math.floor(Math.random() * 200);
export const queryDefaults = {
  staleTime: 60_000,
  retry: (failures: number, error: unknown) =>
    error instanceof ApiError && (error.snapshotPreparing || failures < 2 && error.retryAfterMs !== undefined),
  retryDelay: (attempt: number, error: unknown) =>
    error instanceof ApiError && error.snapshotPreparing
      ? Math.max(error.retryAfterMs ?? 0, Math.min(10_000, 2_000 * 2 ** attempt))
      : (error instanceof ApiError ? error.retryAfterMs : undefined) ?? retryDelay(attempt),
  refetchOnWindowFocus: (query: { state: { dataUpdatedAt: number; errorUpdatedAt: number } }) =>
    Date.now() - Math.max(query.state.dataUpdatedAt, query.state.errorUpdatedAt) >= 60_000,
  refetchIntervalInBackground: false,
  retryOnMount: false,
  refetchOnMount: (query: { state: { error: unknown } }) => !query.state.error,
} as const;

export const snapshotRefresh = {
  refetchInterval: (query: { state: { data?: { refreshing?: boolean }; error: unknown } }) =>
    !query.state.error && query.state.data?.refreshing ? 10_000 : false as const,
};

function requestCancelled(signal: AbortSignal) {
  const reason: unknown = signal.reason;
  return reason instanceof DOMException && reason.name === "AbortError"
    ? reason
    : new DOMException("Request cancelled", "AbortError");
}

function pause(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    if (signal.aborted) { reject(requestCancelled(signal)); return; }
    const abort = () => { clearTimeout(timer); reject(requestCancelled(signal)); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, ms);
    signal.addEventListener("abort", abort, { once: true });
  });
}

export async function resilientFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const request = new Request(input, init);
  for (let attempt = 0; ; attempt++) {
    const deadline = new AbortController();
    const signal = AbortSignal.any([request.signal, deadline.signal]);
    const timer = request.method === "GET"
      ? setTimeout(() => deadline.abort(new RequestTimeoutError("Request Timeout")), 25_000)
      : undefined;
    try {
      const response = await fetch(new Request(request.clone(), { signal }));
      if (request.method !== "GET" || !transientStatus(response.status) || retryAfter(response) !== undefined || attempt === 2)
        return response;
      await response.body?.cancel();
    } catch (error) {
      if (signal.reason instanceof RequestTimeoutError) throw signal.reason;
      if (request.signal.aborted) throw requestCancelled(request.signal);
      if (!(error instanceof TypeError)) throw error;
      if (request.method !== "GET" || attempt === 2) throw new NetworkError(error.message, { cause: error });
    } finally {
      clearTimeout(timer);
    }
    await pause(retryDelay(attempt), request.signal);
  }
}
