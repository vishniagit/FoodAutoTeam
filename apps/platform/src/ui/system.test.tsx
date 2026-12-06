import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Badge, Kpi } from "./primitives";
import { Dialog, Inspector, Tabs } from "./overlays";
import { DataTable } from "./data";
import { FilterBar } from "./FilterBar";
import { readable } from "../i18n/readable";
import { phoneQuery } from "./usePhoneLayout";
import { displayAccent } from "./safe-accents";
import { TableCards } from "./TableCards";
import { ActionFields, actionFields } from "./ActionFields";
import { ContextTableRow } from "./ContextTableRow";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("uses labelled phone cards with the same cells, no nested table scroll, and Enter opens a record", async () => {
  vi.stubGlobal("matchMedia", vi.fn(() => ({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()})));
  const open=vi.fn();
  render(<DataTable caption="Товары" data={[{id:"one", name:"Гранола", amount:1250}]} columns={[{accessorKey:"name",header:"Товар"},{accessorKey:"amount",header:"Цена",meta:{numeric:true}}]} onOpen={open}/>);
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByText("Цена").tagName).toBe("DT");
  fireEvent.keyDown(screen.getByRole("listitem"),{key:"Enter"});
  expect(open).toHaveBeenCalledWith({id:"one",name:"Гранола",amount:1250});
});
it("keeps every financial month and existing action in a card instead of a frozen phone column",()=>{
  const edit=vi.fn();
  render(<TableCards caption="P&L" headings={["Статья","Октябрь","Сентябрь"]}><tr><th>Доставка</th><td><button onClick={edit}>1 200 ₽</button></td><td>800 ₽</td></tr></TableCards>);
  expect(screen.getByText("Октябрь").tagName).toBe("DT");
  expect(screen.getByText("Сентябрь").tagName).toBe("DT");
  fireEvent.click(screen.getByRole("button",{name:"1 200 ₽"}));expect(edit).toHaveBeenCalledOnce();
});
it("preserves the financial row menu when switching a table to phone cards",async()=>{
  const open=vi.fn(), user=userEvent.setup();
  render(<TableCards caption="Расходы" headings={["Статья"]}><ContextTableRow label="Доставка" actions={[{id:"open",label:"Открыть расход",run:open}]}><td>Доставка</td></ContextTableRow></TableCards>);
  screen.getByRole("button").focus();await user.keyboard("{ArrowDown}");
  await user.click(await screen.findByRole("menuitem",{name:"Открыть расход"}));
  expect(open).toHaveBeenCalledOnce();
});
it("shows readable action values and category dictionary names without raw metadata",()=>{
  render(<ActionFields value={{card:{nmID:123,name:"Гранола",characteristics:[{id:7,values:[42]}]},id:"c207c58f-7d0e-4022-872f-81e1b182e990"}} attributes={[{id:"7",name:"Вкус",values:[{id:"42",value:"Ягодный"}]}]}/>);
  expect(screen.getByText("Ягодный")).toBeTruthy();
  expect(screen.getByText("Вкус")).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/nmID|c207c58f|characteristics/);
});
it("uses the same fixed precision for prices, discounts and review previews",()=>{
  expect(actionFields({price:"1250.5",discount:10})).toEqual([["Цена",expect.stringMatching(/1\s250,50\s₽/)],["Скидка","10,00 %"]]);
  expect(actionFields({text:"Спасибо за отзыв",source_id:"internal"})).toEqual([["Ответ покупателю","Спасибо за отзыв"]]);
});
it("has neutral text badges, no missing comparison row, and a full-card launch link", () => {
  render(
    <>
      <Badge>Мои</Badge>
      <Kpi label="Продажи" value={7} href="/sales?provider=wb" hint="30 дней" />
    </>,
  );
  expect(screen.getByText("Мои").querySelector("svg")).toBeNull();
  expect(document.querySelector(".kpi-comparison")).toBeNull();
  expect(
    screen.getByRole("link", { name: "Продажи" }).getAttribute("href"),
  ).toBe("/sales?provider=wb");
});
it("aligns a computed numeric column and keeps text columns unflagged", () => {
  render(
    <DataTable
      caption="Нагрузка"
      data={[{ name: "Ольга", count: 12 }]}
      columns={[
        { accessorKey: "name", header: "Сотрудник" },
        {
          accessorKey: "count",
          header: "Открытые задачи",
          meta: { numeric: true },
        },
      ]}
    />,
  );
  expect(
    screen.getByRole("columnheader", { name: /Открытые задачи/ }).className,
  ).toBe("col-number col-fit numeric");
  expect(screen.getByText("12").closest("td")?.className).toBe(
    "col-number col-fit numeric",
  );
  expect(screen.getByText("Ольга").closest("td")?.className).not.toBe(
    "numeric",
  );
});
it("does not add a keyboard stop for an empty tab panel", () => {
  render(
    <Tabs
      value="all"
      onChange={() => {}}
      items={[{ value: "all", label: "Все" }]}
    />,
  );
  expect(screen.getByRole("tabpanel").tabIndex).toBe(-1);
});
it("returns focus to the opener even when the dialog mounts open", async () => {
  const opener = document.createElement("button");
  opener.textContent = "Открыть поиск";
  document.body.append(opener);
  opener.focus();
  const view = render(
    <Dialog
      open
      onOpenChange={() => {}}
      title="Поиск"
      description="Поиск товаров"
    >
      <input aria-label="Запрос" />
    </Dialog>,
  );
  await waitFor(() =>
    expect(screen.getByRole("textbox")).toBe(document.activeElement),
  );
  view.rerender(
    <Dialog
      open={false}
      onOpenChange={() => {}}
      title="Поиск"
      description="Поиск товаров"
    >
      <input />
    </Dialog>,
  );
  await waitFor(() => expect(document.activeElement).toBe(opener));
  opener.remove();
});
it("keeps the inspector opener when a Radix focus guard receives focus while closing",async()=>{
  const opener=document.createElement("button");opener.textContent="Товар";document.body.append(opener);opener.focus();
  const view=render(<Inspector open={false} onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  view.rerender(<Inspector open onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  await waitFor(()=>expect(screen.getByRole("dialog")).toBeTruthy());
  const guard=document.createElement("span");guard.dataset.radixFocusGuard="";guard.tabIndex=0;document.body.append(guard);
  fireEvent.focusIn(guard);
  view.rerender(<Inspector open={false} onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  await waitFor(()=>expect(document.activeElement).toBe(opener));opener.remove();guard.remove();
});
it("restores the same product control after a table cell remounts during inspection",async()=>{
  const opener=document.createElement("button");opener.dataset.focusKey="product-preview:one";document.body.append(opener);opener.focus();
  const view=render(<Inspector open={false} onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  view.rerender(<Inspector open onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  await waitFor(()=>expect(screen.getByRole("dialog")).toBeTruthy());
  const replacement=opener.cloneNode() as HTMLButtonElement;opener.replaceWith(replacement);
  view.rerender(<Inspector open={false} onOpenChange={()=>{}} title="Товар"><button>Внутри</button></Inspector>);
  await waitFor(()=>expect(document.activeElement).toBe(replacement));replacement.remove();
});
it("opens filters in a phone sheet and restores focus", async () => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
  const user = userEvent.setup();
  render(
    <FilterBar count={2}>
      <input aria-label="Площадка" />
    </FilterBar>,
  );
  const trigger = screen.getByRole("button", { name: "Фильтры (2)" });
  await user.click(trigger);
  expect(screen.getByRole("dialog")).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  expect(phoneQuery).toContain("max-height: 500px");
  expect(phoneQuery).toContain("pointer: coarse");
});
it("renders readable task sources and rejects implementation identifiers in DOM", () => {
  render(
    <>
      {[
        "idea_committee_review",
        "idea_sku_request",
        "S9 · Ошибка в карточке",
      ].map((value) => (
        <p key={value}>{readable(value)}</p>
      ))}
    </>,
  );
  expect(document.body.textContent).toContain("Рассмотреть идею");
  expect(document.body.textContent).not.toMatch(
    /[a-z]+_[a-z_]+|[\da-f]{8}-[\da-f]{4}-[\da-f-]{20,}/i,
  );
});
it("accepts the eight personal accents and rejects unknown values", () => {
  for (const accent of ["graphite", "green", "teal", "blue", "indigo", "violet", "pink", "orange"])
    expect(displayAccent(accent)).toBe(accent);
  expect(displayAccent("unknown")).toBe("graphite");
});
it("H18: phone cards show ten rows, then «Показать ещё (N)»; long text keeps its full value", () => {
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  const data = Array.from({ length: 23 }, (_, i) => ({ id: String(i), name: "Товар " + i, note: "Комментарий и основание строки " + i }));
  render(<DataTable caption="Решения" data={data} columns={[{ accessorKey: "name", header: "Название" }, { accessorKey: "note", header: "Комментарий" }]} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(10);
  expect(screen.getByText("Комментарий и основание строки 0").closest(".col-longtext")).not.toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Показать ещё (13)" }));
  expect(screen.getAllByRole("listitem")).toHaveLength(23);
  expect(screen.queryByRole("button", { name: /Показать ещё/ })).toBeNull();
  vi.unstubAllGlobals();
});
