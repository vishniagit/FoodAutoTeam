import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { Product } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";

type Me = Parameters<typeof useFactoryWizard>[0]["me"];

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { GET: mocks.get, POST: mocks.post } }));
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.clearAllMocks();
});

const reply = (data: unknown, status = 200) => ({
  response: new Response(null, { status }),
  data,
});
const detail = (extra: Record<string, unknown>) => ({
  id: "10:11",
  name: "Чай",
  source: "marketplace",
  complete: false,
  reason: "Справочник категории не загружен",
  loading: false,
  can_load: false,
  attributes: [],
  ...extra,
});
const product = {
  id: "sku",
  name: "Гранола",
  brand: "Slim Team",
  listings: [],
  photos: [],
} as unknown as Product;

function wizard(permissions: string[], answer: Record<string, unknown>) {
  mocks.get.mockImplementation(async (path: string) =>
    path === "/v3/factory/categories/{category_id}"
      ? reply(detail(answer))
      : reply({ items: [], reason: null }),
  );
  mocks.post.mockImplementation(async () =>
    reply(detail({ loading: true, reason: "Характеристики загружаются" }), 202),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(
    () =>
      useFactoryWizard({
        product,
        me: { id: "designer", permissions } as unknown as Me,
        canConfirm: false,
        select: () => {},
      }),
    { wrapper },
  );
  act(() => hook.result.current.chooseCategory("10:11"));
  return hook;
}

it("asks the worker once for a category whose characteristics are not loaded", async () => {
  const { result, rerender } = wizard(["content.write", "mp_actions.write"], { can_load: true });
  await waitFor(() => expect(result.current.category.data?.loading).toBe(true));
  rerender();
  expect(mocks.post).toHaveBeenCalledTimes(1);
  expect(mocks.post).toHaveBeenCalledWith("/v3/factory/categories/{category_id}/load", {
    params: { path: { category_id: "10:11" }, query: { provider: "wb" } },
  });
});

it("does not ask when the catalog cannot be loaded or the user cannot edit cards", async () => {
  const first = wizard(["content.write", "mp_actions.write"], { can_load: false });
  await waitFor(() => expect(first.result.current.category.data?.id).toBe("10:11"));
  first.unmount();
  const second = wizard(["content.read"], { can_load: true });
  await waitFor(() => expect(second.result.current.category.data?.id).toBe("10:11"));
  expect(mocks.post).not.toHaveBeenCalled();
});
