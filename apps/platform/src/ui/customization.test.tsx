import { useState } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { defaultFilters } from "../sections/products/model";
import { api } from "../api/client";
import { sessionKey, type Me } from "../shell/model";
import { SavedViews, migrateLegacyViews } from "./SavedViews";
import { CustomFields } from "./CustomFields";
import { DataTable } from "./data";
import CustomFieldSettings from "../sections/settings/CustomFieldSettings";
import { matchesCustomFilters } from "./custom-field-model";
import {
  customizationResult,
  stableState,
  type CustomField,
  type SavedView,
} from "./customization-api";
import { tableDefaults } from "./table-settings";

const ok = (data: unknown) => ({ data, response: new Response("{}") }) as never;
const me = (roles = ["head"]) =>
  ({
    id: "person",
    tenant_id: "test",
    roles,
    permissions: [
      "catalog.read",
      "catalog.write",
      "tasks.read",
      "suppliers.read",
      "finance.read",
      ...(roles.includes("head") ? ["automation.write"] : []),
    ],
    prefs: {
      theme: "light",
      density: "comfort",
      tables: {},
      products: { layout: "table", views: [] },
      tasks: { scope: "mine", view: "list" },
      views_migrated: { products: true, tasks: true },
    },
  }) as unknown as Me;
const field = (type: CustomField["type"] = "text"): CustomField => ({
  id: "f",
  entity: "product",
  key: "project",
  label: "Проект",
  type,
  options: ["Запуск", "Склад"],
  required: false,
  position: 0,
  active: true,
  version: 1,
});
let views: SavedView[],
  fields: CustomField[],
  values: Record<string, Record<string, { value: unknown; version: number }>>;
let client: QueryClient;
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  document.body.style.pointerEvents = "";
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  Element.prototype.scrollIntoView = vi.fn();
  Element.prototype.hasPointerCapture = () => false;
  Element.prototype.setPointerCapture = () => {};
  Element.prototype.releasePointerCapture = () => {};
  client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity } },
  });
  client.setQueryData(sessionKey, me());
  views = [];
  fields = [];
  values = { a: { project: { value: "Запуск", version: 3 } }, b: {} };
  vi.spyOn(
    api as unknown as {
      GET: (path: string, options?: unknown) => Promise<unknown>;
    },
    "GET",
  ).mockImplementation(async (path) =>
    ok(
      path === "/v3/views"
        ? { items: views }
        : path === "/v3/custom-fields"
          ? { items: fields, can_configure: true }
          : path === "/v3/custom-fields/values"
            ? { items: values }
            : path === "/v3/task-types/company"
              ? {
                  items: [
                    { code: "c_launch", name: "Запуск акции", active: true },
                  ],
                }
              : {},
    ),
  );
  vi.spyOn(api, "PUT").mockImplementation(async () => ok({}));
  // This mock dispatches by two literal paths and does not need the generated overload set.
  const poster = api as unknown as { POST(path: string, options?: unknown): Promise<unknown> };
  vi.spyOn(poster, "POST").mockImplementation(async (path, options) => {
    const body = (options as unknown as { body: Record<string, unknown> }).body;
    if (path === "/v3/views") {
      const view = {
        ...body,
        id: `view-${views.length}`,
        mine: true,
        can_edit: true,
        version: 1,
        position: 0,
      } as SavedView;
      views = [...views, view];
      return ok(view);
    }
    if (path === "/v3/custom-fields") {
      fields = [
        { ...field(body.type as CustomField["type"]), ...body } as CustomField,
      ];
      return ok(fields[0]);
    }
    return ok({});
  });
  vi.spyOn(api, "PATCH").mockImplementation(async (_path, options) => {
    const body = (options as unknown as { body: object }).body;
    views = views.map((v) => ({ ...v, ...body }));
    return ok(views[0]);
  });
});
afterEach(() => {
  cleanup();
  client.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  history.replaceState({}, "", "/");
});
function Harness() {
  const session = useQuery<Me>({
    queryKey: sessionKey,
    queryFn: async () => me(),
    enabled: false,
  });
  const [state, setState] = useState({ search: "" });
  return (
    <>
      <SavedViews
        me={session.data!}
        registry="products"
        state={state}
        defaults={{ search: "" }}
        onChange={(s) => setState({ search: String(s.search ?? "") })}
        tableIds={["products.registry"]}
      />
      <input
        aria-label="Поиск реестра"
        value={state.search}
        onChange={(e) => setState({ search: e.target.value })}
      />
    </>
  );
}
function mount(child: React.ReactNode) {
  return render(
    <QueryClientProvider client={client}>{child}</QueryClientProvider>,
  );
}
async function menu(label: string) {
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: /^Представления:/ }),
  );
  await user.click(await screen.findByRole("menuitem", { name: label }));
}
it("saves a view, marks edits, saves changes and switches to defaults", async () => {
  mount(<Harness />);
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: /^Представления:/ })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.change(screen.getByLabelText("Поиск реестра"), {
    target: { value: "wb" },
  });
  await menu("Сохранить как…");
  fireEvent.change(screen.getByLabelText("Название"), {
    target: { value: "Мои WB" },
  });
  fireEvent.submit(
    screen.getByRole("textbox", { name: "Название" }).closest("form")!,
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: /^Представления:/ }).textContent,
    ).toBe("Вид: Мои WB"),
  );
  fireEvent.change(screen.getByLabelText("Поиск реестра"), {
    target: { value: "ozon" },
  });
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: /^Представления:/ }).textContent,
    ).toContain("изменено"),
  );
  await menu("Сохранить изменения");
  await waitFor(() => expect(views[0].state.search).toBe("ozon"));
  expect(views[0].state.tables).toEqual({
    "products.registry": tableDefaults(),
  });
  await menu("Все");
  expect(
    (screen.getByLabelText("Поиск реестра") as HTMLInputElement).value,
  ).toBe("");
  await menu("Мои представления · Мои WB");
  expect(
    (screen.getByLabelText("Поиск реестра") as HTMLInputElement).value,
  ).toBe("ozon");
});
it("opens a link and falls back with a clear message for an unavailable view", async () => {
  history.replaceState({}, "", "/products?view=shared");
  views = [
    {
      id: "shared",
      name: "Командный",
      registry: "products",
      state: { search: "linked" },
      shared: true,
      mine: false,
      can_edit: false,
      position: 0,
      version: 2,
    },
  ];
  const mounted = mount(<Harness />);
  await waitFor(() =>
    expect(
      (screen.getByLabelText("Поиск реестра") as HTMLInputElement).value,
    ).toBe("linked"),
  );
  mounted.unmount();
  history.replaceState({}, "", "/products?view=missing");
  mount(<Harness />);
  expect(await screen.findByText("Представление недоступно")).toBeTruthy();
  expect(
    (screen.getByLabelText("Поиск реестра") as HTMLInputElement).value,
  ).toBe("");
});
it("does not offer sharing and disables editing a shared view without rights", async () => {
  client.setQueryData(sessionKey, me(["marketplace_manager"]));
  history.replaceState({}, "", "/products?view=shared");
  views = [
    {
      id: "shared",
      name: "Командный",
      registry: "products",
      state: { search: "" },
      shared: true,
      mine: false,
      can_edit: false,
      position: 0,
      version: 2,
    },
  ];
  mount(<Harness />);
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: /^Представления:/ }).textContent,
    ).toBe("Вид: Командный"),
  );
  await userEvent
    .setup()
    .click(screen.getByRole("button", { name: /^Представления:/ }));
  expect(
    screen.queryByRole("menuitem", { name: "Поделиться с командой" }),
  ).toBeNull();
  expect(
    screen
      .getByRole("menuitem", { name: "Переименовать" })
      .getAttribute("data-disabled"),
  ).not.toBeNull();
});
it("migrates old product views once and resumes a partially completed migration", async () => {
  const legacy = me();
  legacy.prefs.views_migrated = {};
  legacy.prefs.products.views = [
    { name: "WB", filters: { ...defaultFilters, provider: "wb" } },
    { name: "Ozon", filters: { ...defaultFilters, provider: "ozon" } },
  ];
  const mark = vi.fn(async () => {
    legacy.prefs.views_migrated = { products: true };
  });
  await migrateLegacyViews(legacy, "products", mark);
  await migrateLegacyViews(legacy, "products", mark);
  expect(views).toHaveLength(2);
  expect(mark).toHaveBeenCalledOnce();
  expect(views.every((v) => v.shared === false)).toBe(true);
  legacy.prefs.views_migrated = {};
  await migrateLegacyViews(legacy, "products", mark);
  expect(views).toHaveLength(2);
});
it("migrates task scope to a personal saved view", async () => {
  const legacy = me();
  legacy.prefs.views_migrated = {};
  await migrateLegacyViews(legacy, "tasks", async () => {});
  expect(views[0].state.preset).toBe("mine");
  expect(views[0].shared).toBe(false);
});
it.each(["text", "number", "date", "select", "url", "bool"] as const)(
  "creates a %s field in settings",
  async (type) => {
    mount(<CustomFieldSettings me={me()} />);
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Создать поле" }));
    fireEvent.change(screen.getByLabelText("Название"), {
      target: { value: "Тест" },
    });
    await userEvent
      .setup()
      .click(screen.getByRole("combobox", { name: "Тип" }));
    await userEvent.setup().click(
      screen.getByRole("option", {
        name: {
          text: "Текст",
          number: "Число",
          date: "Дата",
          select: "Список",
          url: "Ссылка",
          bool: "Да/нет",
        }[type],
      }),
    );
    if (type === "select")
      fireEvent.change(
        screen.getByLabelText("Варианты списка — по одному на строку"),
        { target: { value: "Запуск\nСклад" } },
      );
    fireEvent.submit(screen.getByLabelText("Название").closest("form")!);
    await waitFor(() =>
      expect(api.POST).toHaveBeenCalledWith(
        "/v3/custom-fields",
        expect.objectContaining({
          body: expect.objectContaining({
            type,
            entity: "product",
            label: "Тест",
          }),
        }),
      ),
    );
  },
);
it("saves a single value with its version and preserves the draft on conflict", async () => {
  fields = [field()];
  mount(<CustomFields entity="product" objectId="a" />);
  await userEvent
    .setup()
    .click(await screen.findByRole("button", { name: "Запуск" }));
  fireEvent.change(screen.getByLabelText("Проект"), {
    target: { value: "Новый" },
  });
  (api.PUT as unknown as import("vitest").Mock).mockImplementation(
    async () =>
      ({
        response: new Response(
          JSON.stringify({ detail: "«Проект» изменилось. Обновите страницу" }),
          { status: 409, headers: { "content-type": "application/json" } },
        ),
      }) as never,
  );
  fireEvent.submit(screen.getByLabelText("Проект").closest("form")!);
  expect(
    await screen.findByText("«Проект» изменилось. Обновите страницу"),
  ).toBeTruthy();
  expect((screen.getByLabelText("Проект") as HTMLInputElement).value).toBe(
    "Новый",
  );
  expect(api.PUT).toHaveBeenCalledWith(
    "/v3/custom-fields/values/{entity}/{object_id}",
    expect.objectContaining({
      body: { values: { project: "Новый" }, versions: { project: 3 } },
    }),
  );
});
it("renders fields without editors when writing is forbidden", async () => {
  fields = [field()];
  client.setQueryData(sessionKey, { ...me(), permissions: ["catalog.read"] });
  mount(<CustomFields entity="product" objectId="a" />);
  expect(await screen.findByText("Запуск")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Запуск" })).toBeNull();
});
it("adds a custom column and filters the loaded table page", async () => {
  fields = [field()];
  client.setQueryData(sessionKey, {
    ...me(),
    prefs: {
      ...me().prefs,
      tables: {
        "products.registry": {
          ...tableDefaults(),
          visible: { name: true, cf_project: true },
        },
      },
      registry_tables: {
        "products.registry": {
          customFilters: [{ key: "project", op: "eq", value: "Запуск" }],
        },
      },
    },
  });
  mount(
    <DataTable
      tableId="products.registry"
      caption="Товары Q9"
      data={[
        { id: "a", name: "Первый" },
        { id: "b", name: "Второй" },
      ]}
      columns={[{ accessorKey: "name", header: "Товар" }]}
    />,
  );
  await waitFor(() => expect(screen.getByText("Первый")).toBeTruthy());
  await waitFor(() => expect(screen.queryByText("Второй")).toBeNull());
  expect(screen.getByRole("columnheader", { name: /Проект/ })).toBeTruthy();
  expect(screen.getByText("Запуск")).toBeTruthy();
  expect(api.GET).toHaveBeenCalledWith(
    "/v3/custom-fields/values",
    expect.objectContaining({
      params: { query: { entity: "product", ids: "a,b" } },
    }),
  );
});
it("compares numeric/date ranges and distinguishes false from an empty value", () => {
  expect(
    matchesCustomFilters(
      { project: { value: "12.50", version: 1 } },
      [field("number")],
      [{ key: "project", op: "range", from: "12", to: "13" }],
    ),
  ).toBe(true);
  expect(
    matchesCustomFilters(
      { project: { value: false, version: 1 } },
      [field("bool")],
      [
        { key: "project", op: "filled" },
        { key: "project", op: "eq", value: "false" },
      ],
    ),
  ).toBe(true);
  expect(
    matchesCustomFilters(
      { project: { value: "2026-11-17", version: 1 } },
      [field("date")],
      [{ key: "project", op: "range", from: "2026-12-01" }],
    ),
  ).toBe(false);
  expect(stableState({ b: 1, a: { d: 2, c: 3 } })).toBe(
    stableState({ a: { c: 3, d: 2 }, b: 1 }),
  );
});
it("keeps the server validation message", async () => {
  await expect(
    customizationResult(
      Promise.resolve({
        response: new Response(JSON.stringify({ detail: "Неверная дата" }), {
          status: 422,
        }),
      }),
    ),
  ).rejects.toThrow("Неверная дата");
});

it("reads the parsed error after openapi-fetch consumes the response body", async () => {
  const response = new Response(
    JSON.stringify({ detail: "Серверный конфликт" }),
    { status: 409 },
  );
  await response.json();
  await expect(
    customizationResult(
      Promise.resolve({ response, error: { detail: "Серверный конфликт" } }),
    ),
  ).rejects.toThrow("Серверный конфликт");
});

it("keeps supply views disabled without the server's procurement permission", async () => {
  const manager = me(["marketplace_manager"]);
  client.setQueryData(sessionKey, manager);
  mount(
    <SavedViews
      me={manager}
      registry="supply"
      state={{}}
      defaults={{}}
      onChange={() => {}}
    />,
  );
  expect(
    screen
      .getByRole("button", { name: /^Представления:/ })
      .hasAttribute("disabled"),
  ).toBe(true);
  expect(screen.getByRole("button", { name: /^Представления:/ }).title).toBe(
    "Сохранённые представления недоступны для этой роли",
  );
  expect(api.GET).not.toHaveBeenCalledWith(
    "/v3/views",
    expect.objectContaining({ params: { query: { registry: "supply" } } }),
  );
});

it("task inspector shares one Q9 field block and shows common plus matching scope", async () => {
  fields = [
    { ...field(), entity: "task", key: "common", label: "Общее поле" },
    {
      ...field(),
      entity: "task",
      key: "launch",
      label: "Поле запуска",
      scope: "c_launch",
    },
    {
      ...field(),
      entity: "task",
      key: "design",
      label: "Поле дизайна",
      scope: "c_design",
    },
  ];
  mount(<CustomFields entity="task" objectId="a" scope="c_launch" />);
  expect(await screen.findByText("Поле запуска")).toBeTruthy();
  expect(screen.getByText("Общее поле")).toBeTruthy();
  expect(screen.queryByText("Поле дизайна")).toBeNull();
  expect(screen.getAllByRole("region", { name: "Свои поля" })).toHaveLength(1);
});
it("Q9 task settings create a scoped field in the unified screen", async () => {
  mount(<CustomFieldSettings me={me()} />);
  const user = userEvent.setup();
  await user.click(screen.getByRole("tab", { name: "Задачи" }));
  await user.click(await screen.findByRole("combobox", { name: "Для типа" }));
  await user.click(await screen.findByRole("option", { name: "Запуск акции" }));
  await user.click(screen.getByRole("button", { name: "Создать поле" }));
  fireEvent.change(screen.getByLabelText("Название"), {
    target: { value: "Канал акции" },
  });
  fireEvent.submit(screen.getByLabelText("Название").closest("form")!);
  await waitFor(() =>
    expect(api.POST).toHaveBeenCalledWith(
      "/v3/custom-fields",
      expect.objectContaining({
        body: expect.objectContaining({
          entity: "task",
          scope: "c_launch",
          label: "Канал акции",
        }),
      }),
    ),
  );
});
