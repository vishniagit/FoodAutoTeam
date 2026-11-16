import { act, cleanup, render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { loadWithRetry, lazyWithRetry, recoverDeployment } from "./lazyWithRetry";
import { ErrorBoundary } from "./ErrorBoundary";
import { SlowRequest } from "../shell/SlowRequest";

afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); });
it.each([404, "changed"])("reloads once per session for a missing asset/new entry: %s", async (cause) => {
  const reload = vi.fn();
  vi.stubGlobal("location", { origin: "https://platform.invalid", reload });
  document.head.innerHTML = '<script type="module" src="/assets/index-old.js"></script>';
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url === "/"
    ? new Response('<script type="module" src="/assets/index-new.js"></script>')
    : new Response(null, { status: cause === 404 ? 404 : 200 })));
  const error = new TypeError("Failed to fetch dynamically imported module: https://platform.invalid/assets/Supply.js");
  await recoverDeployment(error);
  await recoverDeployment(error);
  expect(reload).toHaveBeenCalledTimes(1);
  document.head.innerHTML = "";
});
it("does not reload an unchanged release on a proxy 502", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { origin: "https://platform.invalid", reload });
  document.head.innerHTML = '<script type="module" src="/assets/index-old.js"></script>';
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url === "/"
    ? new Response('<script type="module" src="/assets/index-old.js"></script>')
    : new Response(null, { status: 502 })));
  await recoverDeployment(new Error("Failed to fetch dynamically imported module: https://platform.invalid/assets/Supply.js"));
  expect(reload).not.toHaveBeenCalled();
  document.head.innerHTML = "";
});
it("recovers the lazy import with bounded backoff", async () => {
  vi.useFakeTimers();
  const loader = vi.fn().mockRejectedValueOnce(new TypeError("network")).mockResolvedValue("loaded");
  const pending = loadWithRetry(loader);
  await vi.advanceTimersByTimeAsync(399);
  expect(loader).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(await pending).toBe("loaded");
});
it("keeps the shell when every import attempt fails", async () => {
  vi.useFakeTimers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const loader = vi.fn().mockRejectedValue(new Error("network"));
  const Broken = lazyWithRetry(loader);
  render(<><nav>Меню</nav><ErrorBoundary><Suspense fallback={<SlowRequest/>}><Broken/></Suspense></ErrorBoundary></>);
  await act(async () => vi.runAllTimersAsync());
  expect(loader).toHaveBeenCalledTimes(4);
  expect(screen.getByText("Меню")).toBeTruthy();
  expect(screen.getByText("Не удалось загрузить раздел")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Обновить страницу" })).toBeTruthy();
});
it("offers recovery after 15 seconds, with a thin notice after 3", async () => {
  vi.useFakeTimers();
  render(<SlowRequest retry={() => {}}/>);
  expect(screen.queryByText("Данные готовятся…")).toBeNull();
  await act(async () => vi.advanceTimersByTime(3000));
  expect(screen.getByText("Данные готовятся…")).toBeTruthy();
  await act(async () => vi.advanceTimersByTime(12000));
  expect(screen.getByText("Сервер отвечает медленно")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Повторить" })).toBeTruthy();
});
