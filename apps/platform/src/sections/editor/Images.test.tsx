import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Me } from "../../shell/model";
import Images from "./Images";
import { imagesCopy as t, imagesHref } from "./images-copy";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  go: vi.fn(),
  params: new URLSearchParams(),
}));
vi.mock("../../api/client", () => ({
  api: { GET: mocks.get, POST: mocks.post },
}));
vi.mock("../../experience/Navigation", () => ({
  useDrillDown: () => mocks.go,
  useScreenParams: () => mocks.params,
}));
type Reply = Record<string, unknown>;
function serve(overrides: Record<string, Reply> = {}) {
  mocks.get.mockImplementation(async (path: string, init?: { params?: { query?: Reply } }) => {
    const key = Object.keys(overrides).find((k) => path.endsWith(k));
    const data = key
      ? overrides[key]
      : path.endsWith("/availability")
        ? { enabled: true, available: true, reason: null, reason_code: null }
        : path.endsWith("status")
        ? { can_write: true, runner_ready: true, reason: null }
        : path.includes("factory/products")
          ? { id: "sku-1", code: "1201", name: "Батончик" }
          : path.endsWith("/v3/editor/products")
            ? { items: [], next_cursor: null, reason: null, categories: [] }
            : path.includes("workspace")
              ? { assets: [] }
              : { items: [], reason: "Нет данных: ещё нет работ" };
    return { response: new Response(), data, query: init?.params?.query };
  });
}
beforeEach(() => {
  mocks.get.mockReset();
  mocks.post.mockReset();
  mocks.go.mockReset();
  mocks.params = new URLSearchParams();
  serve();
});
afterEach(cleanup);
function enter(write = true, sku = "sku-1") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Images
        sku={sku}
        me={{ permissions: write ? ["content.write"] : [] } as unknown as Me}
      />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const job = (changes: Reply = {}) => ({
  id: "job-1",
  sku_id: "sku-1",
  status: "done",
  message: "Батончик · карточка · вариант 1",
  asset_id: "asset-1",
  image_url: "/api/v3/editor/assets/asset-1/image",
  error: null,
  sku_code: "1201",
  sku_name: "Батончик",
  created_at: new Date().toISOString(),
  card_kind: "features",
  prompt: "Три преимущества",
  saved: false,
  ...changes,
});

it("reuses the attempt key after a lost response and changes it when the prompt changes", async () => {
  mocks.post.mockRejectedValue(new Error("Соединение прервано"));
  const user = enter();
  await user.type(screen.getByLabelText(t.prompt), "Товар на белом столе");
  const generate = screen.getByRole("button", { name: t.generate });
  await waitFor(() =>
    expect((generate as HTMLButtonElement).disabled).toBe(false),
  );
  await user.click(generate);
  await screen.findByText("Соединение прервано");
  const first = mocks.post.mock.calls[0][1].body;
  expect(first.card_kind).toBe("hero");
  await user.click(generate);
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
  expect(mocks.post.mock.calls[1][1].body.idempotency_key).toBe(
    first.idempotency_key,
  );
  await user.type(screen.getByLabelText(t.prompt), " и фрукты");
  await user.click(generate);
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(3));
  expect(mocks.post.mock.calls[2][1].body.idempotency_key).not.toBe(
    first.idempotency_key,
  );
});
it("shows only history without content.write", async () => {
  serve({ "/v3/editor/images/history": { items: [job()], reason: null } });
  enter(false);
  await screen.findByText(t.readonly);
  expect(screen.queryByLabelText(t.prompt)).toBeNull();
  expect(screen.queryByRole("button", { name: t.generate })).toBeNull();
  expect(await screen.findByRole("img", { name: t.result })).toBeTruthy();
  expect(mocks.post).not.toHaveBeenCalled();
});
it("requires a source for edits and explains a disabled runner", async () => {
  serve({
    "/v3/editor/images/status": {
      can_write: true,
      runner_ready: false,
      reason: "Раннер изображений выключен",
    },
  });
  const user = enter();
  await user.click(screen.getByRole("button", { name: t.edit }));
  await user.type(screen.getByLabelText(t.prompt), "Замени фон на светлый");
  await screen.findByText("Раннер изображений выключен");
  expect(
    (screen.getByRole("button", { name: t.generate }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect((screen.getByLabelText(t.upload) as HTMLInputElement).disabled).toBe(
    true,
  );
});
it("fills kind and prompt from the address and from example chips", async () => {
  mocks.params = new URLSearchParams({ kind: "lifestyle", prompt: "Товар на столе" });
  const user = enter();
  expect((screen.getByLabelText(t.prompt) as HTMLTextAreaElement).value).toBe(
    "Товар на столе",
  );
  expect(
    screen.getByRole("button", { name: t.kinds.lifestyle }).getAttribute("aria-pressed"),
  ).toBe("true");
  await user.click(screen.getByRole("button", { name: t.kinds.hero }));
  await user.click(screen.getByRole("button", { name: t.kindPrompts.hero[1] }));
  expect((screen.getByLabelText(t.prompt) as HTMLTextAreaElement).value).toBe(
    t.kindPrompts.hero[1],
  );
  await user.click(screen.getByRole("button", { name: t.change }));
  expect(mocks.go).toHaveBeenCalledWith(imagesHref());
});
it("after generation offers save, another variant and PhotoCraft", async () => {
  mocks.params = new URLSearchParams({ job: "job-1" });
  serve({
    "/v3/editor/images/{job_id}": job(),
    "/v3/editor/images/history": { items: [job()], reason: null },
  });
  mocks.post.mockImplementation(async (path: string) => ({
    response: new Response(),
    data: path.endsWith("save")
      ? { id: "asset-1" }
      : job({ id: "job-2", status: "queued", image_url: null, asset_id: null }),
  }));
  const user = enter();
  const save = await screen.findByRole("button", { name: t.save });
  // The opened job fills the empty form, so a variant repeats its settings.
  expect((screen.getByLabelText(t.prompt) as HTMLTextAreaElement).value).toBe(
    "Три преимущества",
  );
  await user.click(save);
  await screen.findByRole("button", { name: t.saved });
  await user.click(screen.getByRole("button", { name: t.photo }));
  expect(mocks.go).toHaveBeenCalledWith("/editor?mode=photo&sku=sku-1&asset=asset-1");
  await user.click(screen.getByRole("button", { name: t.variant }));
  await waitFor(() =>
    expect(mocks.post.mock.calls.at(-1)?.[0]).toBe("/v3/editor/images"),
  );
  expect(mocks.post.mock.calls.at(-1)?.[1].body.card_kind).toBe("features");
});

// E26: no product selected — a workspace, never an empty page.
const products = {
  items: [
    { id: "p-1", code: "1201", name: "Батончик", photo_url: null, category: "Батончики", images: 0, last_image_at: null },
    { id: "p-2", code: "1202", name: "Зефир", photo_url: null, category: "Зефир", images: 2, last_image_at: new Date().toISOString() },
  ],
  next_cursor: null,
  reason: null,
  categories: ["Батончики", "Зефир"],
};
it("without a product shows the picker, recent gallery, templates and actions", async () => {
  serve({
    "/v3/editor/products": products,
    "/v3/editor/images/history": { items: [job({ saved: true }), job({ id: "job-0", status: "failed", image_url: null, asset_id: null })], reason: null },
  });
  const user = enter(true, "");
  expect(screen.getByRole("button", { name: t.start })).toBeTruthy();
  const grid = await screen.findByRole("list", { name: t.pickerTitle });
  expect(within(grid).getByText(t.needs)).toBeTruthy();
  expect(within(grid).getByText(t.inProduct(2))).toBeTruthy();
  const gallery = await screen.findByRole("list", { name: t.recentTitle });
  const savedButton = within(gallery).getByRole("button", { name: t.savedShort });
  expect(savedButton.hasAttribute("disabled")).toBe(true);
  expect(within(gallery).getAllByTitle(t.savedHint)).toEqual([
    within(gallery).getByText(t.savedShort, { selector: ".badge" }),
    savedButton,
  ]);
  expect(within(gallery).getByText(t.status.failed)).toBeTruthy();
  for (const kind of ["hero", "features", "lifestyle"] as const)
    expect(screen.getByText(t.kindText[kind])).toBeTruthy();
  // A template prompt carries over to the product that is picked next.
  await user.click(screen.getByRole("button", { name: t.kindPrompts.lifestyle[0] }));
  await screen.findByRole("button", { name: t.templateClear });
  await user.click(within(grid).getByRole("button", { name: t.openProduct("Батончик") }));
  expect(mocks.go).toHaveBeenCalledWith(
    imagesHref("p-1", { kind: "lifestyle", prompt: t.kindPrompts.lifestyle[0] }),
  );
  await user.click(within(gallery).getAllByRole("button", { name: t.repeat })[0]);
  expect(mocks.go).toHaveBeenLastCalledWith(
    imagesHref("sku-1", { kind: "features", prompt: "Три преимущества" }),
  );
  await user.click(within(gallery).getAllByRole("button", { name: t.openJob("Батончик") })[0]);
  expect(mocks.go).toHaveBeenLastCalledWith(imagesHref("sku-1", { job: "job-1" }));
});
it("filters products and offers a reset when nothing matches", async () => {
  serve({ "/v3/editor/products": { ...products, items: [], reason: "нет данных" } });
  const user = enter(true, "");
  await screen.findByText(t.noProducts);
  expect(screen.queryByRole("button", { name: t.resetFilters })).toBeNull();
  await user.click(screen.getByRole("button", { name: t.filterWithout }));
  await waitFor(() =>
    expect(
      mocks.get.mock.calls.some(
        ([path, init]) =>
          path === "/v3/editor/products" && init.params.query.without_images === true,
      ),
    ).toBe(true),
  );
  await user.click(await screen.findByRole("button", { name: t.resetFilters }));
  expect(
    screen.getByRole("button", { name: t.filterAll }).getAttribute("aria-pressed"),
  ).toBe("true");
});
it("shows the running job and the queue position on top", async () => {
  serve({
    "/v3/editor/images/history": {
      items: [
        job({ id: "run", status: "running", image_url: null, asset_id: null }),
        job({ id: "wait", status: "queued", image_url: null, asset_id: null, sku_name: "Зефир" }),
      ],
      reason: null,
    },
  });
  const user = enter(true, "");
  await screen.findByText(t.queueTitle);
  expect(screen.getByText(t.queuePosition(1))).toBeTruthy();
  // Empty gallery: one line with an action, never a blank block.
  const empty = screen.getByText(t.recentEmpty);
  expect(empty).toBeTruthy();
  await user.click(screen.getAllByRole("button", { name: t.open })[1]);
  expect(mocks.go).toHaveBeenCalledWith(imagesHref("sku-1", { job: "wait" }));
});
