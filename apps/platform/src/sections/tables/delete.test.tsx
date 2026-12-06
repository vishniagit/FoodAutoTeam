import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenAddress } from "../../experience/address";
import Tables from "./Tables";
import { t } from "./copy";
import { canDelete, type Table } from "./model";

type Me = Parameters<typeof Tables>[0]["me"];

const mocks = vi.hoisted(() => ({ get: vi.fn(), remove: vi.fn(), success: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { GET: mocks.get, DELETE: mocks.remove } }));
vi.mock("sonner", () => ({ toast: { success: mocks.success } }));

const me: Me = {
  id: "manager",
  tenant_id: "training",
  name: "Менеджер",
  roles: ["marketplace_manager"],
  effective_roles: ["marketplace_manager"],
  permissions: ["tables.read", "tables.write"],
  can_read_chats: false,
  live_writes: false,
  sections: [],
  domain_roles: {},
  available_roles: {},
  display_settings: {},
  prefs: {} as Me["prefs"],
};
const own: Table = {
  id: "own",
  name: "Закупки",
  description: "",
  owner: me.id,
  version: 4,
  source_kind: "user",
};
const shared: Table = {
  ...own,
  id: "shared",
  name: "Расходы",
  owner: "colleague",
  acl: { write: ["marketplace_manager"] },
};
const system: Table = {
  ...own,
  id: "system:products",
  name: "Товары",
  source_kind: "system",
};
const admin = { ...me, roles: ["custom_admin"], effective_roles: ["admin"] };

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function renderList(items: Table[], user = me, tab = "own") {
  mocks.get.mockImplementation(async (path) => ({
    data: path === "/v3/tables" ? { items } : { items: [] },
    response: new Response(),
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ScreenAddress.Provider value={`/tables?tab=${tab}`}>
        <Tables me={user} select={vi.fn()} go={vi.fn()} />
      </ScreenAddress.Provider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

it.each([
  { table: own, user: me, allowed: true, reason: "" },
  { table: shared, user: me, allowed: false, reason: t.deletePermission },
  { table: shared, user: admin, allowed: true, reason: "" },
  { table: system, user: admin, allowed: false, reason: t.deleteSystem },
  { table: own, user: { ...me, permissions: ["tables.read"] }, allowed: false, reason: t.deleteWritePermission },
])("shows the card delete action only with server permissions ($table.id, $allowed)", async ({
  table, user, allowed, reason,
}) => {
  const actor = renderList([table], user, "all");
  await actor.click(await screen.findByRole("button", { name: `Действия блока: ${table.name}` }));
  expect(canDelete(table, user)).toBe(allowed);
  const menu = screen.getByRole("menu");
  if (allowed) {
    expect(within(menu).getByRole("menuitem", { name: t.remove })
      .hasAttribute("data-danger")).toBe(true);
  } else {
    expect(within(menu).queryByRole("menuitem", { name: t.remove })).toBeNull();
    expect(within(menu).getByRole("menuitem", { name: reason }).getAttribute("aria-disabled")).toBe("true");
  }
});

it("requires confirmation and supports cancel and Escape", async () => {
  const actor = renderList([own]);
  const trigger = await screen.findByRole("button", { name: `Действия блока: ${own.name}` });
  for (const cancel of ["button", "escape"]) {
    await actor.click(trigger);
    await actor.click(screen.getByRole("menuitem", { name: t.remove }));
    const dialog = await screen.findByRole("dialog", { name: t.deleteTableQuestion(own.name) });
    expect(within(dialog).getByText(t.deleteDescription)).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: t.remove }).classList.contains("danger")).toBe(true);
    if (cancel === "button") await actor.click(within(dialog).getByRole("button", { name: t.cancel }));
    else await actor.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }
  expect(mocks.remove).not.toHaveBeenCalled();
});

it("deletes in sequence with table versions, reports failures and refreshes the list", async () => {
  const conflict = { ...own, id: "conflict", name: "Устаревшая версия", version: 7 };
  const last = { ...own, id: "last", name: "Снимок", version: 12 };
  const items = [own, conflict, last];
  const actor = renderList(items);
  let releaseFirst!: () => void;
  mocks.remove.mockImplementation(async (_path, { params: { path: { identity } } }) => {
    if (identity === own.id) await new Promise<void>((resolve) => { releaseFirst = resolve; });
    if (identity === conflict.id) return { response: new Response(null, { status: 409 }) };
    items.splice(items.findIndex((table) => table.id === identity), 1);
    return { data: { ok: true }, response: new Response() };
  });

  for (const table of [...items]) {
    await actor.click(await screen.findByRole("checkbox", { name: t.selectTable(table.name) }));
  }
  await actor.click(screen.getByRole("button", { name: t.deleteSelected(3) }));
  const dialog = screen.getByRole("dialog", { name: t.deleteSelectedQuestion(3) });
  await actor.click(within(dialog).getByRole("button", { name: t.remove }));
  expect(mocks.remove).toHaveBeenCalledTimes(1);
  releaseFirst();
  const status = await within(dialog).findByText(t.deletedTables(2));
  expect(status).toBeTruthy();
  expect(within(dialog).getByRole("listitem").textContent).toContain(conflict.name);
  expect(mocks.remove.mock.calls).toEqual([own, conflict, last].map((table) => [
    "/v3/tables/{identity}",
    { params: { path: { identity: table.id } }, body: { version: table.version } },
  ]));
  expect(mocks.success).toHaveBeenCalledWith(t.deletedTables(2));
  await actor.click(within(dialog).getByText(t.close, { selector: "button", exact: true }));
  expect(screen.queryByRole("checkbox", { name: t.selectTable(own.name) })).toBeNull();
  expect(screen.queryByRole("checkbox", { name: t.selectTable(last.name) })).toBeNull();
  expect(screen.getByRole("checkbox", { name: t.selectTable(conflict.name) }).getAttribute("aria-checked")).toBe("true");
  expect(mocks.get.mock.calls.filter(([path]) => path === "/v3/tables")).toHaveLength(2);
});
