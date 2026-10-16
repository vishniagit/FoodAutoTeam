export type ApiOptions={signal?:AbortSignal;timeoutMs?:number};
export async function api<T>(url: string, method = 'GET', body?: unknown, options?:ApiOptions): Promise<T> {
  const controller=options?new AbortController():null;
  let timedOut=false;
  const abort=()=>controller?.abort();
  if(options?.signal?.aborted)abort();
  else options?.signal?.addEventListener('abort',abort,{once:true});
  const timer=options?.timeoutMs?setTimeout(()=>{timedOut=true;abort();},options.timeoutMs):null;
  try {
  const response = await fetch('/api' + url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
    signal:controller?.signal,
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
  return await response.json();
  }catch(error){
    if(timedOut)throw new Error('Сервер не ответил вовремя. Обновите данные перед повторным сохранением.');
    throw error;
  }finally{
    if(timer!==null)clearTimeout(timer);
    options?.signal?.removeEventListener('abort',abort);
  }
}
