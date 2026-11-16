import { lazy } from "react";

const reloadKey = "platform:chunk-reload";
const delays = [400, 1200, 3000];
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const entry = (html: string) => html.match(/<script[^>]+src=["']([^"']+)["']/)?.[1];
const importUrl = (error: unknown) => {
  const text = error instanceof Error ? error.message : String(error);
  return text.match(/https?:\/\/[^\s"')]+\.js(?:\?[^\s"')]+)?/)?.[0];
};

/** Only an actual missing asset or a changed HTML entry can reload the page. */
export async function recoverDeployment(error: unknown) {
  const url = importUrl(error);
  if (!url || new URL(url).origin !== location.origin) return;
  try {
    const [asset, html] = await Promise.all([
      fetch(url, { method: "HEAD", cache: "no-store", signal: AbortSignal.timeout(5000) }),
      fetch("/", { cache: "no-store", signal: AbortSignal.timeout(5000) }),
    ]);
    const current = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute("src");
    const next = html.ok ? entry(await html.text()) : undefined;
    const changed = current && next && new URL(next, location.origin).href !== new URL(current, location.origin).href;
    if (asset.status !== 404 && !changed) return;
    // Kept for the whole browser session: a broken release cannot loop reloads.
    if (sessionStorage.getItem(reloadKey)) return;
    sessionStorage.setItem(reloadKey, "1");
    location.reload();
  } catch { /* Offline/storage restrictions still end at the route boundary. */ }
}

export async function loadWithRetry<T>(load: () => Promise<T>): Promise<T> {
  let failure: unknown;
  // In a production bundle all emitted JS imports are relative to /assets/.
  // A dependency's error URL must never replace the requested screen module:
  // it may have a completely different default export (e.g. TaskDetails).
  const specifier = import.meta.env.PROD ? load.toString().match(/\bimport\(["']([^"']+)["']\)/)?.[1] : undefined;
  const originalUrl = specifier ? new URL(specifier, import.meta.url).href : undefined;
  for (let attempt = 0; attempt <= delays.length; attempt++) {
    try {
      // Browsers remember a failed module URL. A fresh URL really retries it.
      const url = attempt ? originalUrl ?? importUrl(failure) : undefined;
      return url && new URL(url).origin === location.origin
        ? await import(/* @vite-ignore */ `${url}${url.includes("?") ? "&" : "?"}x1_retry=${attempt}`) as T
        : await load();
    } catch (error) {
      failure = error;
      if (attempt < delays.length) await wait(delays[attempt]);
    }
  }
  await recoverDeployment(failure);
  throw failure;
}

export const lazyWithRetry: typeof lazy = (load) => lazy(() => loadWithRetry(load));
