import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { AttentionTable } from "./AttentionFilter";

it("filters marked rows and retains the count, legend and ability to reset", () => {
  const rows = [{ name: "Сигнал", marked: true }, { name: "Обычная строка", marked: false }];
  const view = render(
    <AttentionTable rows={rows} marked={(row) => row.marked}>
      {(visible) => <ul>{visible.map((row) => <li key={row.name}>{row.name}</li>)}</ul>}
    </AttentionTable>,
  );
  expect(screen.getByText("1 требует внимания")).toBeTruthy();
  expect(screen.getByText("Серьёзно")).toBeTruthy();
  expect(screen.getByText("Критично")).toBeTruthy();
  const filter = screen.getByRole("checkbox", { name: "Только требующие внимания" });
  fireEvent.click(filter);
  expect(screen.getByText("Сигнал")).toBeTruthy();
  expect(screen.queryByText("Обычная строка")).toBeNull();
  view.rerender(
    <AttentionTable rows={rows.slice(1)} marked={(row) => row.marked}>
      {(visible) => <ul>{visible.map((row) => <li key={row.name}>{row.name}</li>)}</ul>}
    </AttentionTable>,
  );
  expect(screen.getByText("0 требуют внимания")).toBeTruthy();
  fireEvent.click(filter);
  expect(screen.getByText("Обычная строка")).toBeTruthy();
});
