import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FileInput, Input, Select, Textarea } from "./primitives";
import { DefectDecision } from "../sections/products/CatalogImport";
afterEach(cleanup);
it("connects labels, hints and errors to each field", () => {
  render(
    <>
      <Input label="Название" hint="Как на упаковке" error="Укажите название" />
      <Textarea label="Основание" hint="Источник данных" />
      <Select
        label="Статус"
        value="active"
        options={[{ value: "active", label: "Активный" }]}
        onChange={() => {}}
      />
    </>,
  );
  const input = screen.getByRole("textbox", { name: "Название" });
  expect(input.getAttribute("aria-invalid")).toBe("true");
  const ids = input.getAttribute("aria-describedby")!.split(" ");
  expect(ids.map((id) => document.getElementById(id)?.textContent)).toEqual([
    "Как на упаковке",
    "Укажите название",
  ]);
  expect(screen.getByLabelText("Основание")).toBeTruthy();
  expect(screen.getByRole("combobox", { name: "Статус" })).toBeTruthy();
});
it("chooses a file, announces its size, and clears both input and callback", async () => {
  const user = userEvent.setup(),
    change = vi.fn();
  render(<FileInput label="Матрица" accept=".xlsx" onFileChange={change} />);
  const input = screen.getByLabelText("Матрица") as HTMLInputElement;
  const file = new File(["sheet"], "матрица.xlsx", {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  await user.upload(input, file);
  expect(screen.getByRole("status").textContent).toContain(
    "матрица.xlsx · 5 Б",
  );
  expect(change).toHaveBeenLastCalledWith(file);
  await user.click(screen.getByRole("button", { name: "Убрать" }));
  expect(input.files?.length).toBe(0);
  expect(change).toHaveBeenLastCalledWith(null);
});
it("keeps defect reasons separate and retains version in the selected decision", () => {
  const decide = vi.fn();
  render(
    <>
      {["Первый", "Второй"].map((kind, i) => (
        <DefectDecision
          key={kind}
          row={{
            id: String(i),
            version: 7,
            kind,
            status: "open",
            can_decide: true,
          }}
          write
          busy={false}
          decide={decide}
        />
      ))}
    </>,
  );
  const cards = screen.getAllByRole("article");
  fireEvent.change(within(cards[0]).getByLabelText("Основание решения"), {
    target: { value: "Сверено с файлом" },
  });
  expect(
    within(cards[1])
      .getByRole("button", { name: "Принять" })
      .hasAttribute("disabled"),
  ).toBe(true);
  fireEvent.click(within(cards[0]).getByRole("button", { name: "Исправить" }));
  expect(decide).not.toHaveBeenCalled();
  expect(within(cards[0]).getByRole("status").textContent).toContain(
    "Исправьте исходную строку",
  );
  fireEvent.click(
    within(cards[0]).getByRole("button", { name: "Игнорировать" }),
  );
  expect(decide).toHaveBeenCalledWith({
    id: "0",
    version: 7,
    status: "dismissed",
    reason: "Игнорировать: Сверено с файлом",
  });
});
