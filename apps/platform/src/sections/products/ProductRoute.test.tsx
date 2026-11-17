import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  useRouterState,
} from "@tanstack/react-router";
import { ScreenCache } from "../../experience/ScreenCache";
import {
  DrillLink,
  ScrollMemory,
  useScreenState,
} from "../../experience/Navigation";
import ProductScreen from "./ProductScreen";

vi.mock("../../ui/DragDrop", () => ({
  useObjectFileDrop: () => ({ handlers: {}, state: null }),
}));
vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<typeof import("@tanstack/react-query")>()),
  useQuery: ({ queryKey }: { queryKey: unknown[] }) => ({
    isPending: false,
    error: null,
    refetch: vi.fn(),
    data: queryKey.includes("customization")
      ? {items: [], can_configure: false}
      : queryKey.includes("detail")
      ? {
          product: {
            id: "sku-1",
            name: "Гранола",
            code: "SL-1",
            status: "active",
            marketplaces: ["wb"],
            photo_url: null,
            revenue: { value: null, reason: "Источник не загружен" },
            units: { value: null },
            price: { value: null },
            stock: { value: null },
          },
          offers: [],
        }
      : queryKey.includes("status-reasons")
        ? []
        : { id: "head", permissions: [] },
  }),
}));
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
function Registry() {
  const [search, setSearch] = useScreenState("search", "Орехи");
  return (
    <>
      <h1>Товары</h1>
      <input
        aria-label="Поиск товара"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      <DrillLink href="/products/sku-1" title="Открыть гранолу" />
    </>
  );
}
function Workspace() {
  const address = useRouterState({ select: (s) => s.location.href });
  const id = new URL(address, "http://test").pathname.split("/")[2];
  return (
    <main id="content">
      <ScrollMemory />
      <ScreenCache identity="head" screen={address}>
        {id ? <ProductScreen id={id} /> : <Registry />}
      </ScreenCache>
    </main>
  );
}
it("opens /products/:id as a page and Back restores list filters and scroll", async () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  const scrollTo = vi.fn();
  vi.stubGlobal("scrollTo", scrollTo);
  vi.spyOn(document.documentElement, "scrollHeight", "get").mockReturnValue(
    4000,
  );
  const memory = createMemoryHistory({
    initialEntries: ["/products?provider=wb"],
  });
  const root = createRootRoute({ component: Workspace });
  const list = createRoute({ getParentRoute: () => root, path: "/products" });
  const detail = createRoute({
    getParentRoute: () => root,
    path: "/products/$id",
  });
  const router = createRouter({
    routeTree: root.addChildren([list, detail]),
    history: memory,
    scrollRestoration: () => false,
  });
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><RouterProvider router={router} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Поиск товара"), {
    target: { value: "Миндаль" },
  });
  Object.defineProperty(window, "scrollY", { value: 480, configurable: true });
  fireEvent.scroll(window);
  fireEvent.click(screen.getByRole("link", { name: "Открыть гранолу" }));
  expect(
    await screen.findByRole("heading", { level: 1, name: "Гранола" }),
  ).toBeTruthy();
  expect(router.state.location.pathname).toBe("/products/sku-1");
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Назад к товарам" }));
  await waitFor(() =>
    expect(router.state.location.href).toBe("/products?provider=wb"),
  );
  expect(
    (screen.getByLabelText("Поиск товара") as HTMLInputElement).value,
  ).toBe("Миндаль");
  expect(scrollTo).toHaveBeenCalledWith({ top: 480, behavior: "instant" });
});
