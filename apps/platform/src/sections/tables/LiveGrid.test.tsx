import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ComponentProps } from "react";
import DataEditor, {
  CompactSelection,
  GridCellKind,
} from "@glideapps/glide-data-grid";
import LiveGrid from "./LiveGrid";
import { layoutOf, type GridEntry } from "./adaptive";
import type { Column, Row } from "./model";
import { t } from "./copy";
const capture = vi.hoisted(() => ({ props: undefined as unknown }));
vi.mock("@glideapps/glide-data-grid", async (original) => ({
  ...(await original<object>()),
  default: (props: unknown) => {
    capture.props = props;
    return <div />;
  },
}));
vi.mock("../../ui/canvas-color", () => ({ canvasColor: () => "rgb(0, 0, 0)" }));
const column: Column = {
  id: "c",
  key: "name",
  title: "Название",
  type: "text",
  position: 0,
  hidden: false,
  width: 160,
  version: 1,
};
const rows: Row[] = [
  { id: "a", cells: { name: "А" }, position: 0, version: 1 },
  { id: "b", cells: { name: "Б" }, position: 1, version: 1 },
];
const entries: GridEntry[] = [
  { group: { key: "g", value: "Группа", count: 2, columns: {} } },
  { row: rows[1] },
];
function mount(writable = true, field = column) {
  const write = vi.fn(),
    inspect = vi.fn(),
    remove = vi.fn(),
    setSelection = vi.fn();
  render(
    <LiveGrid
      columns={[field]}
      rows={rows}
      entries={entries}
      layout={layoutOf()}
      writable={writable}
      write={write}
      inspect={inspect}
      remove={remove}
      selection={[]}
      setSelection={setSelection}
      more={false}
      loadMore={vi.fn()}
      resize={vi.fn()}
      runs={[]}
      widths={vi.fn()}
      reorder={vi.fn()}
      toggleGroup={vi.fn()}
      autoSize={0}
    />,
  );
  return { write, inspect, remove, setSelection };
}
const grid = () => capture.props as ComponentProps<typeof DataEditor>;
beforeEach(() => {
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: { load: vi.fn().mockResolvedValue([]) },
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(900);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "fonts");
});
it("uses displayed row identities for context actions, selection and pasted blocks", async () => {
  const actions = mount();
  act(() => {
    grid().onCellContextMenu!([0, 1], { preventDefault: vi.fn() } as never);
  });
  fireEvent.click(screen.getByRole("menuitem", { name: t.deleteRows }));
  await act(async () => {});
  expect(actions.remove).toHaveBeenCalledWith(rows[1]);
  act(() =>
    grid().onGridSelectionChange!({
      rows: CompactSelection.fromArray([0, 1]),
      columns: CompactSelection.empty(),
    }),
  );
  expect(actions.setSelection).toHaveBeenCalledWith(["b"]);
  act(() =>
    (
      grid().onPaste as (
        target: [number, number],
        values: string[][],
      ) => boolean
    )([0, 0], [["Заголовок"], ["Правка"]]),
  );
  expect(actions.write).toHaveBeenCalledWith([
    { row_id: "b", key: "name", value: "Правка" },
  ]);
  expect(grid().getCellContent([0, 0]).kind).toBe(GridCellKind.Text);
  const header = grid().getCellContent([0, 0]);
  expect("readonly" in header && header.readonly).toBe(true);
});
it("does not offer a row menu on aggregate rows and never mutates a read-only table", () => {
  const actions = mount(false);
  act(() =>
    grid().onCellContextMenu!([0, 0], { preventDefault: vi.fn() } as never),
  );
  expect(screen.queryByRole("menu")).toBeNull();
  act(() =>
    grid().onCellContextMenu!([0, 1], { preventDefault: vi.fn() } as never),
  );
  expect(screen.queryByRole("menuitem", { name: t.deleteRows })).toBeNull();
  act(() =>
    (
      grid().onPaste as (
        target: [number, number],
        values: string[][],
      ) => boolean
    )([0, 1], [["Правка"]]),
  );
  expect(actions.write).not.toHaveBeenCalled();
});

it("keeps canvas checkbox clearance and toggles once at the edge of its 32px target", () => {
  const actions = mount(true, {...column, key: "checked", type: "checkbox", width: 24});
  const event = {button: 0, localEventX: 42, localEventY: 24, bounds: {x: 0, y: 0, width: 56, height: 48}, preventDefault: vi.fn()};
  const rendered = grid().columns[0];
  expect("width" in rendered ? rendered.width : 0).toBeGreaterThanOrEqual(56);
  expect(grid().rowMarkerWidth).toBeGreaterThanOrEqual(56);
  expect(grid().rowHeight).toBeGreaterThanOrEqual(48);
  expect(grid().headerHeight).toBeGreaterThanOrEqual(48);
  expect(grid().theme?.checkboxMaxSize).toBe(18);
  act(() => grid().onCellClicked!([0, 1], event as never));
  expect(event.preventDefault).toHaveBeenCalledOnce();
  expect(actions.write).toHaveBeenCalledExactlyOnceWith([{row_id: "b", key: "checked", value: true}]);
  expect(actions.inspect).not.toHaveBeenCalled();
  act(() => grid().onCellClicked!([0, 1], {...event, localEventX: 45} as never));
  expect(actions.write).toHaveBeenCalledOnce();
});

it("never toggles a read-only canvas checkbox", () => {
  const actions = mount(false, {...column, key: "checked", type: "checkbox"});
  act(() => grid().onCellClicked!([0, 1], {button: 0, localEventX: 80, localEventY: 24, bounds: {width: 160, height: 48}, preventDefault: vi.fn()} as never));
  expect(actions.write).not.toHaveBeenCalled();
});
