import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ActionPreview } from "./overlays";
import { DataTable } from "./data";
import { Money, EmptyState, JobProgress } from "./primitives";
afterEach(cleanup);
it("requires an explicit review before a dry run and cannot execute twice", async () => {
  const user = userEvent.setup();
  const complete = vi.fn();
  render(
    <ActionPreview
      title="Цена"
      before="490 ₽"
      after="520 ₽"
      onComplete={complete}
    />,
  );
  expect((screen.getByRole("button") as HTMLButtonElement).disabled).toBe(true);
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button"));
  expect(complete).toHaveBeenCalledOnce();
  expect((screen.getByRole("button") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByRole("status").textContent).toContain("не выполнялись");
});
it("sorts numeric amounts as numbers and opens the selected record with Enter", async () => {
  const user = userEvent.setup();
  const open = vi.fn();
  render(
    <DataTable
      data={[
        { name: "Дорогой", amount: 1000 },
        { name: "Дешёвый", amount: 20 },
      ]}
      caption="Цены"
      columns={[
        { accessorKey: "name", header: "Товар" },
        { accessorKey: "amount", header: "Сумма" },
      ]}
      onOpen={open}
    />,
  );
  await user.click(screen.getByRole("button", { name: /Сумма/ }));
  expect(screen.getAllByRole("row")[1].textContent).toContain("Дешёвый");
  screen.getAllByRole("row")[1].focus();
  await user.keyboard("{Enter}");
  expect(open).toHaveBeenCalledWith({ name: "Дешёвый", amount: 20 });
});
it("shows an empty search result and the missing money reason", () => {
  render(
    <>
      <DataTable data={[]} columns={[]} caption="Пустая таблица" />
      <Money value={null} reason="Источник не подключён" />
      <EmptyState title="Нет доступа" reason="Нужны права руководителя" />
    </>,
  );
  expect(screen.getByText("Ничего не найдено")).toBeTruthy();
  expect(screen.getByText("Источник не подключён")).toBeTruthy();
  expect(screen.getByText("Нужны права руководителя")).toBeTruthy();
});
it("exposes job progress and distinguishes a failed run from success", () => {
  render(<JobProgress label="Создание фото" value={30} state="error" />);
  expect(screen.getByRole("progressbar").getAttribute("value")).toBe("30");
  expect(screen.getByText("Ошибка · повтор вручную")).toBeTruthy();
});
it("opens a registry row with one click and leaves its action buttons independent", async () => {
  const user = userEvent.setup(), open = vi.fn(), action = vi.fn();
  render(<DataTable caption="Реестр" data={[{id: "x", name: "Запись"}]} onOpen={open} columns={[
    {accessorKey: "name", header: "Имя"},
    {id: "action", header: "Действие", cell: () => <button onClick={action}>Изменить</button>},
  ]}/>);
  await user.click(screen.getByRole("button", {name: "Изменить"}));
  expect(action).toHaveBeenCalledTimes(1); expect(open).not.toHaveBeenCalled();
  await user.click(screen.getByRole("cell", {name: "Запись"}));
  expect(open).toHaveBeenCalledTimes(1);
});

it("renders every row of a short list even when the screen asks for a virtual window", () => {
  // Release 57 regression: a short list asked for `virtual`, the hook turned the window off,
  // and the table still read rows from the empty virtual window.
  render(
    <DataTable
      virtual
      data={[
        { name: "Гранола", amount: 1000 },
        { name: "Батончик", amount: 20 },
      ]}
      caption="Короткий список"
      columns={[
        { accessorKey: "name", header: "Товар" },
        { accessorKey: "amount", header: "Сумма" },
      ]}
    />,
  );
  expect(screen.getByText("Гранола")).toBeTruthy();
  expect(screen.getByText("Батончик")).toBeTruthy();
});
