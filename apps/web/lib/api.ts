export async function api<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api' + url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = typeof data.detail === 'string'
      ? data.detail
      : Array.isArray(data.detail)
        ? data.detail.map((item: {msg: string;loc: string[]}) => `${item.loc.slice(1).join('.')}: ${item.msg}`).join('; ')
        : response.status === 401 ? 'Требуется вход' : `Ошибка запроса (${response.status})`;
    throw Object.assign(new Error(message), {status: response.status});
  }
  return response.json();
}
