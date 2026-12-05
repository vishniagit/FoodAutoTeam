import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  act,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { BlockMenu } from "./BlockMenu";
import { BlockMenuPanel } from "./BlockMenuPanel";
import { catalogBlock } from "../experience/block-catalog";
import { ScreenAddress } from "../experience/address";
import {
  detailAddress,
  periodLabel,
  responseEvidence,
  shownText,
  tableTSV,
} from "./BlockMenu-model";
beforeAll(() => {
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.hasPointerCapture = () => false;
  vi.stubGlobal(
    "PointerEvent",
    class extends MouseEvent {
      pointerType: string;
      constructor(type: string, init: PointerEventInit = {}) {
        super(type, init);
        this.pointerType = init.pointerType || "mouse";
      }
    },
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  experienceState.current = null;
});
vi.mock("./AIAvailability", () => ({ useAIAvailability: () => ({ available: true }) }));
const experienceState = vi.hoisted(() => ({ current: null as unknown }));
vi.mock("../sections/ai/BlockAI", () => ({ default: ({ context }: { context: unknown }) => <output data-testid="block-ai">{JSON.stringify(context)}</output> }));
vi.mock("../experience/context", () => ({
  useExperience: () => experienceState.current,
}));
const block = catalogBlock("sales", "trend", "Динамика продаж")!;
function example(href?: string) {
  return render(
    <ScreenAddress.Provider value="/sales?period=2026-10-01:2026-10-31&provider=wb">
      <BlockMenu block={block} href={href}>
        <section data-testid="block">
          <h2>Продажи</h2>
          <strong>12 345 ₽</strong>
          <input aria-label="Поиск" />
        </section>
      </BlockMenu>
    </ScreenAddress.Provider>,
  );
}
describe("BlockMenu", () => {
  it("opens at right click, offers only applicable actions and returns focus after Escape", async () => {
    example("/sales?tab=trends");
    fireEvent.contextMenu(screen.getByTestId("block"), {
      clientX: 200,
      clientY: 250,
    });
    expect(await screen.findByRole("menu")).toBeTruthy();
    expect(
      screen.getByRole("menuitem", { name: "Открыть подробно" }),
    ).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Скачать" })).toBeNull();
    expect(
      screen.queryByRole("menuitem", { name: "Скопировать значение" }),
    ).toBeNull();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: /Действия блока/ }),
    );
  });
  it("starts with the description for a block without a destination", async () => {
    example();
    await userEvent.click(
      screen.getByRole("button", { name: /Действия блока/ }),
    );
    const items = await screen.findAllByRole("menuitem");
    expect(items[0].textContent).toBe("Что это за блок");
    expect(
      screen.queryByRole("menuitem", { name: "Открыть подробно" }),
    ).toBeNull();
  });
  it("supports keyboard button and Shift+F10", async () => {
    example();
    const button = screen.getByRole("button", { name: /Действия блока/ });
    button.focus();
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("menu")).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    fireEvent.keyDown(button, { key: "F10", shiftKey: true });
    expect(await screen.findByRole("menu")).toBeTruthy();
  });
  it("preserves Shift+right click, fields and selected text", () => {
    example();
    const block = screen.getByTestId("block");
    expect(fireEvent.contextMenu(block, { shiftKey: true })).toBe(true);
    expect(fireEvent.contextMenu(screen.getByRole("textbox"))).toBe(true);
    vi.spyOn(window, "getSelection").mockReturnValue({
      toString: () => "выделено",
    } as Selection);
    expect(fireEvent.contextMenu(block)).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });
  it("opens after 500ms touch; movement, cancellation and release abort the timer", async () => {
    vi.useFakeTimers();
    example();
    const block = screen.getByTestId("block");
    fireEvent.pointerDown(block, {
      pointerType: "touch",
      clientX: 10,
      clientY: 10,
    });
    act(() => vi.advanceTimersByTime(499));
    expect(screen.queryByRole("menu")).toBeNull();
    await act(async () => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByRole("menu")).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    fireEvent.pointerDown(block, {
      pointerType: "touch",
      clientX: 10,
      clientY: 10,
    });
    fireEvent.pointerMove(block, {
      pointerType: "touch",
      clientX: 40,
      clientY: 10,
    });
    act(() => vi.advanceTimersByTime(600));
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.pointerDown(block, { pointerType: "touch" });
    fireEvent.pointerCancel(block);
    act(() => vi.advanceTimersByTime(600));
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.pointerDown(block, { pointerType: "touch" });
    fireEvent.pointerUp(block);
    act(() => vi.advanceTimersByTime(600));
    expect(screen.queryByRole("menu")).toBeNull();
  });
  it("keeps a nested block's menu from also opening its parent", async () => {
    render(
      <BlockMenu block={block}>
        <section>
          <BlockMenu block={{ ...block, title: "Вложенный" }}>
            <article data-testid="inner">Данные</article>
          </BlockMenu>
        </section>
      </BlockMenu>,
    );
    fireEvent.contextMenu(screen.getByTestId("inner"));
    expect((await screen.findAllByRole("menu")).length).toBe(1);
    expect(screen.getByRole("menu").getAttribute("aria-label")).toContain(
      "Вложенный",
    );
  });
  it("shows KPI copy and delegates supported export/hide actions", async () => {
    const download = vi.fn(),
      hide = vi.fn();
    render(
      <BlockMenu block={block} kind="kpi" download={download} hide={hide}>
        <section>
          <strong>10 ₽</strong>
        </section>
      </BlockMenu>,
    );
    await userEvent.click(
      screen.getByRole("button", { name: /Действия блока/ }),
    );
    expect(
      screen.getByRole("menuitem", { name: "Скопировать значение" }),
    ).toBeTruthy();
    await userEvent.click(screen.getByRole("menuitem", { name: "Скачать" }));
    expect(download).toHaveBeenCalledOnce();
    await userEvent.click(
      screen.getByRole("button", { name: /Действия блока/ }),
    );
    await userEvent.click(
      screen.getByRole("menuitem", { name: "Скрыть блок" }),
    );
    expect(hide).toHaveBeenCalledOnce();
  });
});
it("explains server completeness and basis without claiming unknown data is complete", () => {
  const view = render(
    <BlockMenuPanel
      block={block}
      mode="how"
      period="01.10.2026 — 31.10.2026"
      evidence={{
        complete: false,
        issues: [{ title: "отчёта WB" }],
        basis: "По месяцу начисления",
        calculation: "Продажи − Возвраты",
      }}
      close={() => {}}
      go={() => {}}
    />,
  );
  expect(screen.getByRole("status").textContent).toBe(
    "Предварительно: не хватает отчёта WB",
  );
  expect(screen.getByText("Продажи − Возвраты")).toBeTruthy();
  view.rerender(
    <BlockMenuPanel
      block={block}
      mode="how"
      period="Октябрь"
      close={() => {}}
      go={() => {}}
    />,
  );
  expect(screen.getByRole("status").textContent).toBe(
    "Полнота не подтверждена сервером",
  );
  view.rerender(
    <BlockMenuPanel
      block={block}
      mode="how"
      period="Октябрь"
      evidence={{ complete: true }}
      close={() => {}}
      go={() => {}}
    />,
  );
  expect(screen.getByRole("status").textContent).toBe("Полные данные");
});
it("preserves the current period and filters in a drill destination", () => {
  expect(
    detailAddress(
      "/products?tab=registry",
      "/sales?provider=wb&period=2026-10-01:2026-10-31&token=secret",
    ),
  ).toBe("/products?tab=registry&provider=wb&period=2026-10-01%3A2026-10-31");
  expect(periodLabel("/sales?period=2026-10-01:2026-10-31")).toBe(
    "01.10.2026 — 31.10.2026",
  );
});
it("extracts visible text and TSV while excluding hidden data and controls", () => {
  const root = document.createElement("div");
  root.innerHTML =
    '<table><thead><tr><th>Товар</th><th>Цена</th></tr></thead><tbody><tr><td>Мюсли</td><td>100 ₽<span hidden>секрет</span><button>Редактировать</button></td></tr></tbody></table><span class="sr-only">скрыто</span><p style="display:none">секрет</p>';
  document.body.append(root);
  expect(shownText(root)).not.toMatch(/секрет|скрыто|Редактировать/);
  expect(tableTSV(root.querySelector("table")!)).toBe(
    "Товар\tЦена\nМюсли\t100 ₽",
  );
  root.remove();
});
it("collects only server explanations and does not manufacture completeness", () => {
  expect(
    responseEvidence({ value: "100", secret: "hidden" }).complete,
  ).toBeUndefined();
  const evidence = responseEvidence({
    rows: [
      { complete: true },
      {
        complete: false,
        auto: { calculation: "Продажи минус возвраты" },
        issues: [{ title: "Нет отчёта" }],
      },
    ],
  });
  expect(evidence.complete).toBe(false);
  expect(evidence.calculation).toEqual(["Продажи минус возвраты"]);
  expect(evidence.issues).toEqual(["Нет отчёта"]);
});

it("opens the block explanation for reports.read with only visible values and safe filters", async () => {
  experienceState.current = { me: { permissions: ["reports.read"], roles: ["marketplace_manager"] } };
  render(
    <ScreenAddress.Provider value="/sales?provider=wb&month=2026-10&token=hidden-token">
      <BlockMenu block={block}>
        <section>
          <strong>20 ₽</strong>
          <span hidden>hidden-value</span>
          <span className="sr-only">offscreen</span>
        </section>
      </BlockMenu>
    </ScreenAddress.Provider>,
  );
  await userEvent.click(screen.getByRole("button", { name: /Действия блока/ }));
  await userEvent.click(
    screen.getByRole("menuitem", { name: "Спросить ИИ об этом блоке" }),
  );
  const text = (await screen.findByTestId("block-ai")).textContent!;
  expect(text).toContain("Динамика продаж");
  expect(text).toContain("20 ₽");
  expect(text).toContain('"provider":"wb"');
  expect(text).toContain("10.2026");
  expect(text).not.toMatch(/hidden-value|offscreen|hidden-token/);
});

it("copies the visible animated number once and keeps its accessibility/measure copies out", () => {
  const root = document.createElement("strong");
  root.innerHTML =
    '<span class="animated-number"><span class="sr-only">1 234 ₽</span><span class="number-measure" style="visibility:hidden" aria-hidden="true">1 234 ₽</span><span class="number-ink" aria-hidden="true">1 234 ₽</span></span>';
  document.body.append(root);
  expect(shownText(root)).toBe("1 234 ₽");
  root.remove();
});

it("includes saved visible filters in a drill even when the URL has no filter parameters", () => {
  expect(
    detailAddress("/products", "/sales", {
      provider: "ozon",
      category: "Завтраки",
      token: "hidden",
    }),
  ).toBe(
    "/products?provider=ozon&category=%D0%97%D0%B0%D0%B2%D1%82%D1%80%D0%B0%D0%BA%D0%B8",
  );
});

it("discovers the table when opened with Enter before any pointer interaction", async () => {
  render(
    <BlockMenu block={block} kind="table">
      <section>
        <table>
          <thead>
            <tr>
              <th>Товар</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Мюсли</td>
            </tr>
          </tbody>
        </table>
      </section>
    </BlockMenu>,
  );
  screen.getByRole("button", { name: /Действия блока/ }).focus();
  await userEvent.keyboard("{Enter}");
  expect(
    await screen.findByRole("menuitem", { name: "Скопировать таблицу" }),
  ).toBeTruthy();
});
