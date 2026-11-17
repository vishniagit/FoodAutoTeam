import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenLayout, ScreenBlock } from "./ScreenLayout";
import { ScreenAddress } from "./address";
import { BlockProjection } from "./block-context";
import type { Prefs } from "../shell/model";
import { blockDefaults } from "./model";
const state = vi.hoisted(() => ({
  prefs: { screen_layouts: {} } as Prefs,
  update: vi.fn(),
}));
vi.mock("./context", () => ({
  useExperience: () => ({
    me: { prefs: state.prefs, permissions: [] },
    update: state.update,
  }),
}));
vi.mock("../ui/BlockMenu", () => ({
  BlockMenu: ({ children }: { children: React.ReactNode }) => children,
}));
afterEach(() => {
  cleanup();
  state.prefs = { screen_layouts: {} } as Prefs;
  state.update.mockReset();
});
function lastPatch() {
  const change = state.update.mock.lastCall![0];
  return typeof change === "function" ? change(state.prefs) : change;
}
function example(page = "sales:overview") {
  return (
    <ScreenAddress.Provider value="/sales">
      <ScreenLayout page={page}>
        <div>
          <p>Фильтры</p>
          <ScreenBlock id="trend" title="Динамика">
            <p>График продаж</p>
          </ScreenBlock>
          <ScreenBlock id="summary" title="Показатели">
            <p>123 ₽</p>
          </ScreenBlock>
        </div>
      </ScreenLayout>
    </ScreenAddress.Provider>
  );
}
it("stores a move under the current tab only and allows keyboard reordering", () => {
  state.prefs.screen_layouts = {
    "finance:pnl": { blocks: [{ ...blockDefaults("summary"), width: "half" }] },
  };
  const view = render(example());
  fireEvent.click(screen.getByRole("button", { name: "Настроить экран" }));
  fireEvent.keyDown(
    screen.getByRole("button", { name: "Переместить: Показатели" }),
    { key: "ArrowUp" },
  );
  const patch = lastPatch();
  expect(
    patch.screen_layouts["sales:overview"].blocks.map(
      (block: { id: string }) => block.id,
    ),
  ).toEqual(["summary", "trend"]);
  expect(patch.screen_layouts["finance:pnl"]).toEqual(
    state.prefs.screen_layouts["finance:pnl"],
  );
  state.prefs = { ...state.prefs, ...patch };
  view.rerender(example("sales:trends"));
  expect(
    document
      .querySelector('[data-layout="sales:trends"] [data-block]')
      ?.getAttribute("data-block"),
  ).toBe("trend");
});
it("keeps hidden blocks discoverable, shows them again and resets only this tab", () => {
  state.prefs.screen_layouts = {
    "sales:overview": {
      blocks: [
        { ...blockDefaults("trend"), hidden: true },
        { ...blockDefaults("summary"), width: "half" },
      ],
    },
    "sales:trends": { blocks: [{ ...blockDefaults("chart"), hidden: true }] },
  };
  const view = render(example());
  expect(screen.queryByText("График продаж")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Показать" }));
  state.prefs = { ...state.prefs, ...lastPatch() };
  view.rerender(example());
  expect(screen.getByText("График продаж")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Настроить экран" }));
  fireEvent.click(
    screen.getByRole("button", { name: "Сбросить к стандартному" }),
  );
  expect(lastPatch().screen_layouts).toEqual({
    "sales:trends": state.prefs.screen_layouts["sales:trends"],
  });
});
it("projects the same selected component and omits the other block's data", () => {
  render(
    <BlockProjection.Provider
      value={{
        block_id: "sales.trend",
        route: "/sales",
        tab: "overview",
        added_at: "2026-11-17T00:00:00Z",
      }}
    >
      {example()}
    </BlockProjection.Provider>,
  );
  expect(screen.getByText("График продаж")).toBeTruthy();
  expect(screen.queryByText("123 ₽")).toBeNull();
  expect(screen.queryByRole("button", { name: "Настроить экран" })).toBeNull();
});
it("reorders its own drag payload without intercepting file uploads", () => {
  const fileDrop = vi.fn((event: React.DragEvent) => event.defaultPrevented);
  render(<ScreenLayout page="products:registry" onDrop={fileDrop}>
    <ScreenBlock id="summary" title="Показатели"><p>Показатели товара</p></ScreenBlock>
    <ScreenBlock id="registry" title="Реестр"><p>Таблица товаров</p></ScreenBlock>
  </ScreenLayout>);
  const target = screen.getByRole("region", {name: "Реестр"});
  const files = {types: ["Files"], getData: () => "", files: []};
  fireEvent.drop(target, {dataTransfer: files});
  expect(fileDrop).toHaveReturnedWith(false);
  fireEvent.click(screen.getByRole("button", {name: "Настроить экран"}));
  fileDrop.mockClear();
  fireEvent.drop(target, {dataTransfer: files});
  expect(fileDrop).toHaveReturnedWith(false);
  fileDrop.mockClear();
  fireEvent.drop(target, {dataTransfer: {types: ["application/slimteam-block"], getData: () => "summary"}});
  expect(fileDrop).not.toHaveBeenCalled();
  expect(lastPatch().screen_layouts["products:registry"].blocks.map((block: {id: string}) => block.id)).toEqual(["registry", "summary"]);
});
