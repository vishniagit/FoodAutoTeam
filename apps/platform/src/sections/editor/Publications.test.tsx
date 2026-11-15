import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import Publications from "./Publications";
import { e } from "./copy";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", () => ({
  api: { GET: mocks.get, POST: mocks.post },
}));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function setup(canRevoke: boolean) {
  const asset = {
    id: "asset",
    name: "Экспорт",
    publication: {
      id: "publication",
      status: "published",
      url: "https://platform.slimteam.ru/media/example.png",
    },
  };
  mocks.get.mockResolvedValue({ data: [asset], response: new Response() });
  mocks.post.mockResolvedValue({
    data: { ...asset.publication, status: "revoked", url: null },
    response: new Response(),
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <Publications sku="sku" canRevoke={canRevoke} />
    </QueryClientProvider>,
  );
}

it("shows a public link to designers while hiding revocation", async () => {
  setup(false);
  expect((await screen.findByRole("link")).getAttribute("href")).toContain(
    "/media/",
  );
  expect(screen.getByText(e.published)).toBeTruthy();
  expect(screen.queryByRole("button", { name: e.revoke })).toBeNull();
});

it("requires a separate confirmation before a head revokes a publication", async () => {
  setup(true);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: e.revoke }));
  expect(mocks.post).not.toHaveBeenCalled();
  expect(screen.getByText(e.revokeNotice)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: e.revokeConfirm }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/v3/editor/publications/{publication_id}/revoke",
      {
        params: { path: { publication_id: "publication" } },
        body: { confirmed: true },
      },
    ),
  );
});
