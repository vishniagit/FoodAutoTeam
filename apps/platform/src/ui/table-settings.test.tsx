import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import { sessionKey, type Me } from "../shell/model";
import { DataTable } from "./data";
import { TableRows } from "./TableRows";
import { Dialog } from "./overlays";
import { flushTablePreferences } from "./table-preferences";
import {
  moveColumn,
  resolveTableSettings,
  tableCsv,
  tableDefaults,
  tableGroupId,
} from "./table-settings";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
const descriptors = [
  { id: "name", label: "Товар" },
  { id: "units", label: "Шт" },
  { id: "new", label: "Новый" },
];
it("keeps bounded pivot group identities compatible with server exports", () => {
  expect(tableGroupId("WB")).toBe("09387407b5ca2c9c");
  expect(tableGroupId("Итого · 📦")).toBe("5db86b053b3b0fa5");
  expect(tableGroupId("Очень длинное имя".repeat(1000))).toHaveLength(16);
});
it("ignores removed columns, shows new columns, clamps widths and preserves a hidden column", () => {
  const actual = resolveTableSettings(descriptors, {
    ...tableDefaults(),
    visible: { units: false, old: true },
    order: ["old", "units", "name", "units"],
    widths: { old: 80, name: 9000 },
  });
  expect(actual.order).toEqual(["units", "name", "new"]);
  expect(actual.visible).toEqual({ name: true, units: false, new: true });
  expect(actual.widths).toEqual({ name: 1200 });
});
it("resets to the screen defaults, retains a selection checkbox and never hides the last column", () => {
  expect(
    resolveTableSettings(
      [...descriptors, { id: "select", label: "Выбор", required: true }],
      undefined,
      ["name"],
    ).visible,
  ).toEqual({ name: true, units: false, new: false, select: true });
  expect(
    resolveTableSettings([{ id: "name", label: "Товар" }], {
      ...tableDefaults(),
      visible: { name: false },
    }).visible.name,
  ).toBe(true);
  expect(moveColumn(["name", "units"], "units", -1)).toEqual(["units", "name"]);
  expect(moveColumn(["name", "units"], "name", -1)).toEqual(["name", "units"]);
});
const columns = [
  { accessorKey: "name", header: "Товар" },
  { accessorKey: "units", header: "Шт", meta: { numeric: true } },
];
const data = [{ id: "a", name: "Гранола", units: 3 }];
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(sessionKey, {
    id: "person",
    tenant_id: "team",
    prefs: { theme: "light", density: "spacious", tables: {} },
    permissions: [],
  } as unknown as Me);
  const saves: Me["prefs"][] = [];
  vi.spyOn(mockApi, "PUT").mockImplementation(async (_url, options) => {
    const prefs = (options as unknown as { body: Me["prefs"] }).body;
    saves.push(prefs);
    return { data: prefs, response: new Response("{}") } as never;
  });
  const view = render(
    <QueryClientProvider client={client}>
      <DataTable
        tableId="test.first"
        caption="Товары"
        columns={columns}
        data={data}
      />
      <DataTable
        tableId="test.second"
        caption="Второй список"
        columns={columns}
        data={data}
      />
    </QueryClientProvider>,
  );
  return { client, saves, view };
}
it("debounces 800 ms, keeps edits of two tables and current unrelated preferences, and applies widths/density/order", async () => {
  const { client, saves } = setup();
  const user = userEvent.setup();
  await user.click(screen.getAllByRole("button", { name: "Вид таблицы" })[0]);
  const dialog = screen.getByRole("dialog");
  await user.click(within(dialog).getByRole("checkbox", { name: "Шт" }));
  const grip = within(dialog).getByRole("button", { name: "Шт" });
  fireEvent.keyDown(grip, { key: "ArrowUp", altKey: true });
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await user.click(screen.getAllByRole("button", { name: "Вид таблицы" })[1]);
  await user.click(
    within(screen.getByRole("dialog")).getByRole("checkbox", { name: "Товар" }),
  );
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  const original = client.getQueryData<Me>(sessionKey)!;
  act(() =>
    client.setQueryData(sessionKey, {
      ...original,
      prefs: { ...original.prefs, accent: "teal" },
    }),
  );
  expect(saves).toHaveLength(0);
  await waitFor(() => expect(saves).toHaveLength(1), { timeout: 1600 });
  expect(saves[0].tables["test.first"].visible?.units).toBe(false);
  expect(saves[0].tables["test.first"].order?.[0]).toBe("units");
  expect(saves[0].tables["test.second"].visible?.name).toBe(false);
  expect(saves[0].accent).toBe("teal");
  expect(
    document
      .querySelector('[data-table-id="test.first"]')
      ?.getAttribute("data-table-density"),
  ).toBe("spacious");
});
it("applies persisted visibility, order, widths, density and wrap after remount", () => {
  const client = new QueryClient();
  client.setQueryData(sessionKey, {
    id: "a",
    tenant_id: "t",
    prefs: {
      tables: {
        saved: {
          ...tableDefaults(),
          visible: { name: false, units: true },
          order: ["units", "name"],
          widths: { units: 180 },
          density: "compact",
          wrap: 2,
        },
      },
    },
  });
  render(
    <QueryClientProvider client={client}>
      <DataTable
        tableId="saved"
        caption="Товары"
        columns={columns}
        data={data}
      />
    </QueryClientProvider>,
  );
  expect(screen.queryByRole("columnheader", { name: /Товар/ })).toBeNull();
  expect(document.querySelector("col")?.style.width).toBe("180px");
  expect(
    document.querySelector(".data-table")?.getAttribute("data-table-density"),
  ).toBe("compact");
  expect(
    document.querySelector(".data-table")?.getAttribute("data-table-wrap"),
  ).toBe("2");
});
it("supports dialog focus, Escape, local keyboard resizing, and reset", async () => {
  const user = userEvent.setup();
  render(
    <DataTable
      tableId="preview.test"
      caption="Товары"
      data={data}
      columns={columns}
      defaultVisible={["name"]}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Вид таблицы" });
  await user.click(trigger);
  await waitFor(() =>
    expect(screen.getByRole("dialog").contains(document.activeElement)).toBe(
      true,
    ),
  );
  await user.click(screen.getByRole("checkbox", { name: "Шт" }));
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  const separator = screen.getByRole("separator", {
    name: "Ширина столбца: Шт",
  });
  fireEvent.keyDown(separator, { key: "ArrowRight" });
  expect(separator.getAttribute("aria-valuenow")).toBe("136");
  await user.click(trigger);
  await user.click(
    screen.getByRole("button", { name: "Сбросить к стандарту" }),
  );
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.queryByRole("columnheader", { name: /Шт/ })).toBeNull();
});
it("keeps row controls, numeric sorting, merged group labels and detail rows through the compositional API", async () => {
  const clicked = vi.fn();
  render(
    <TableRows
      tableId="preview.rows"
      caption="Товары"
      headings={["Товар", "Шт"]}
    >
      <tr>
        <th rowSpan={2}>Гранола</th>
        <td className="numeric">12</td>
      </tr>
      <tr>
        <td className="numeric">3</td>
      </tr>
      <tr>
        <td colSpan={2}>
          <button onClick={clicked}>Подробнее</button>
        </td>
      </tr>
    </TableRows>,
  );
  expect(screen.getAllByText("Гранола")).toHaveLength(2);
  expect(screen.getByText("3").closest("td")?.classList).toContain("numeric");
  expect(screen.getByText("3").closest("td")?.classList).toContain("col-fit");
  await userEvent.click(screen.getByRole("button", { name: "Подробнее" }));
  expect(clicked).toHaveBeenCalledOnce();
  expect(
    screen.getByRole("button", { name: "Подробнее" }).closest("td")?.colSpan,
  ).toBe(2);
});
it("exports the selected order and escapes spreadsheet formulas", () => {
  expect(
    tableCsv(
      ["Шт", "Товар"],
      [
        [3, "=danger"],
        [0, 'a"b'],
      ],
    ),
  ).toBe('\uFEFF"Шт";"Товар"\r\n"3";"\'=danger"\r\n"0";"a""b"');
});

it("flushes the pending view before export and keeps the chosen density", async () => {
  for (const method of [
    "hasPointerCapture",
    "setPointerCapture",
    "releasePointerCapture",
    "scrollIntoView",
  ]) {
    vi.stubGlobal(method, vi.fn());
    Object.defineProperty(HTMLElement.prototype, method, {
      configurable: true,
      value: method === "hasPointerCapture" ? () => false : vi.fn(),
    });
  }
  const { client, saves } = setup();
  const user = userEvent.setup();
  await user.click(screen.getAllByRole("button", { name: "Вид таблицы" })[0]);
  await user.click(screen.getByRole("combobox", { name: "Плотность таблицы" }));
  await user.click(screen.getByRole("option", { name: "Компактно" }));
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(
    document
      .querySelector('[data-table-id="test.first"]')
      ?.getAttribute("data-table-density"),
  ).toBe("compact");
  await act(() => flushTablePreferences(client));
  expect(saves).toHaveLength(1);
  expect(saves[0].tables["test.first"].density).toBe("compact");
});

it("resizes by dragging and fits the column to contents on double click", () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    measureText: () => ({ width: 200 }),
  } as never);
  render(
    <DataTable
      tableId="preview.resize"
      caption="Товары"
      columns={columns}
      data={data}
    />,
  );
  const separator = screen.getByRole("separator", {
    name: "Ширина столбца: Шт",
  });
  fireEvent.mouseDown(separator, { clientX: 120 });
  fireEvent.mouseMove(document, { clientX: 200 });
  fireEvent.mouseUp(document, { clientX: 200 });
  expect(separator.getAttribute("aria-valuenow")).toBe("200");
  fireEvent.doubleClick(separator);
  expect(separator.getAttribute("aria-valuenow")).toBe("248");
});

it("searches visible source values and updates the results when a matching column is hidden", async () => {
  const user = userEvent.setup();
  render(
    <DataTable
      tableId="preview.search"
      caption="Товары"
      columns={columns}
      data={data}
    />,
  );
  await user.type(
    screen.getByRole("textbox", { name: "Поиск в таблице: Товары" }),
    "3",
  );
  expect(screen.getByText("Гранола")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Вид таблицы" }));
  await user.click(screen.getByRole("checkbox", { name: "Шт" }));
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.queryByText("Гранола")).toBeNull();
});

it("keeps pinned selection on the left and actions on the right after a saved reorder", () => {
  const client = new QueryClient();
  client.setQueryData(sessionKey, {
    id: "a",
    tenant_id: "t",
    prefs: {
      tables: {
        pinned: {
          ...tableDefaults(),
          order: ["actions", "units", "name", "select"],
        },
      },
    },
  });
  render(
    <QueryClientProvider client={client}>
      <DataTable
        tableId="pinned"
        caption="Товары"
        columns={[
          ...columns,
          { id: "select", header: "Выбор", cell: () => null },
        ]}
        data={data}
        onOpen={() => {}}
      />
    </QueryClientProvider>,
  );
  expect(
    [...document.querySelectorAll("thead th")].map((cell) =>
      cell.getAttribute("data-column"),
    ),
  ).toEqual(["select", "units", "name", "actions"]);
  expect((document.querySelector("thead th") as HTMLElement).style.left).toBe(
    "0px",
  );
  expect(
    (document.querySelectorAll("thead th")[1] as HTMLElement).style.left,
  ).toBe("48px");
  expect(
    (document.querySelector("thead th:last-child") as HTMLElement).style.right,
  ).toBe("0px");
});

it("opens column settings on an empty source and preserves its explanation", async () => {
  render(
    <TableRows
      tableId="preview.empty"
      caption="Поставщики"
      headings={["Поставщик", "Количество"]}
      emptyState={<p>Поставщиков пока нет</p>}
    >
      {[]}
    </TableRows>,
  );
  expect(screen.getByText("Поставщиков пока нет")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Вид таблицы" }));
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByRole("checkbox", { name: "Поставщик" })).toBeTruthy();
});

it("sorts quantities by their source number while retaining the unit and numeric alignment", async () => {
  render(
    <TableRows
      tableId="preview.units"
      caption="Изменения"
      headings={["Товар", "Было"]}
    >
      <tr key="a">
        <td>Большой</td>
        <td className="numeric" data-sort-value="100">
          100 шт
        </td>
      </tr>
      <tr key="b">
        <td>Малый</td>
        <td className="numeric" data-sort-value="20">
          20 шт
        </td>
      </tr>
    </TableRows>,
  );
  await userEvent.click(screen.getByRole("button", { name: /Было/ }));
  const rows = document.querySelectorAll("tbody tr");
  expect(rows[0].textContent).toContain("Малый");
  expect(rows[0].querySelector("td.numeric")?.textContent).toBe("20 шт");
});

it("returns focus to the table view button inside an inspector after closing its nested dialog", async () => {
  render(
    <Dialog
      open
      title="Подробности"
      description="Товар"
      onOpenChange={() => {}}
    >
      <DataTable
        tableId="preview.nested"
        caption="Факторы"
        columns={columns}
        data={data}
      />
    </Dialog>,
  );
  const button = screen.getByRole("button", {
    name: "Вид таблицы",
  });
  await userEvent.click(button);
  expect(screen.getAllByRole("dialog", { hidden: true })).toHaveLength(2);
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(document.activeElement).toBe(button));
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
});
