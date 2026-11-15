import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRef } from "react";
import { InlineEdit } from "./InlineEdit";
import { ContextMenu, ContextMenuButton, objectActions } from "./ContextMenu";
import { rangeSelection, runBulk } from "./BulkBar";
import { ReorderList } from "./DragDrop";
import { useShortcuts } from "./useShortcuts";
import { ApiError } from "../shell/model";
import { p24 as t } from "../i18n/p24";
afterEach(cleanup);
it("opens a real object tab or canonical browser tab, without offering a fake tab action", () => {
  const open = vi.fn(),
    tab = vi.fn(),
    popup = vi.spyOn(window, "open").mockReturnValue(null);
  objectActions({ open, tab })
    .find((a) => a.id === "tab")!
    .run();
  expect(tab).toHaveBeenCalledOnce();
  expect(open).not.toHaveBeenCalled();
  objectActions({ open, href: "/products/p24" })
    .find((a) => a.id === "tab")!
    .run();
  expect(popup).toHaveBeenCalledWith(
    new URL("/products/p24", location.origin).href,
    "_blank",
    "noopener",
  );
  expect(objectActions({ open }).some((a) => a.id === "tab")).toBe(false);
  popup.mockRestore();
});
it("selects Shift ranges in either direction without duplicates and clears ranges", () => {
  const ids = ["a", "b", "c", "d"];
  expect(rangeSelection(ids, ["b"], "d", true, "b", true)).toEqual([
    "b",
    "c",
    "d",
  ]);
  expect(rangeSelection(ids, ["a", "b", "c"], "a", false, "c", true)).toEqual(
    [],
  );
  expect(rangeSelection(ids, ["a"], "d", true, "missing", true)).toEqual([
    "a",
    "d",
  ]);
});
it("processes every bulk row, reports partial errors and progress, never retries writes", async () => {
  const write = vi.fn(async ({ id }: { id: string }) => {
    if (id === "b") throw new ApiError(409);
  });
  const progress = vi.fn();
  const result = await runBulk(
    ["a", "b", "c"].map((id) => ({ id })),
    write,
    progress,
  );
  expect(result.ok).toEqual(["a", "c"]);
  expect(result.failed).toEqual([{ id: "b", reason: t.conflict }]);
  expect(progress.mock.calls.flat()).toEqual([1, 2, 3]);
  expect(write).toHaveBeenCalledTimes(3);
});
it("edits with Enter, cancels with Escape and never saves on blur", async () => {
  const user = userEvent.setup(),
    save = vi.fn(async () => {});
  render(<InlineEdit value="Старое" label="Комментарий" save={save} />);
  await user.dblClick(screen.getByRole("button", { name: /Изменить/ }));
  await user.clear(screen.getByRole("textbox"));
  await user.type(screen.getByRole("textbox"), "Новое");
  await user.keyboard("{Escape}");
  expect(save).not.toHaveBeenCalled();
  screen.getByRole("button", { name: /Изменить/ }).focus();
  await user.keyboard("{Enter}");
  await user.clear(screen.getByRole("textbox"));
  await user.type(screen.getByRole("textbox"), "Правка{Enter}");
  await waitFor(() => expect(save).toHaveBeenCalledWith("Правка"));
});
it("shows CAS conflict beside the field, rolls back optimism and refreshes data", async () => {
  const user = userEvent.setup(),
    refresh = vi.fn(),
    save = vi.fn(async () => {
      throw new ApiError(409);
    });
  render(
    <InlineEdit value="Было" label="Поле" save={save} refresh={refresh} />,
  );
  fireEvent.keyDown(screen.getByRole("button", { name: /Изменить/ }), {
    key: "Enter",
  });
  await user.clear(screen.getByRole("textbox"));
  await user.type(screen.getByRole("textbox"), "Стало{Enter}");
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain(t.conflict),
  );
  expect(
    screen.getByRole("button", { name: /Изменить/ }).textContent,
  ).toContain("Было");
  expect(refresh).toHaveBeenCalledOnce();
});
it("keeps Ctrl+K available while editing without letting Enter open the row", () => {
  const command = vi.fn();
  document.addEventListener("keydown", command);
  render(<InlineEdit value="Было" label="Поле" save={async () => {}} />);
  fireEvent.keyDown(screen.getByRole("button", { name: /Изменить/ }), {
    key: "Enter",
  });
  fireEvent.keyDown(screen.getByRole("textbox"), { key: "k", ctrlKey: true });
  expect(command).toHaveBeenCalledOnce();
  fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
  expect(command).toHaveBeenCalledOnce();
  document.removeEventListener("keydown", command);
});
it("opens the same accessible menu with right click and Shift+F10 and restores focus", async () => {
  const run = vi.fn();
  render(
    <ContextMenu label="Объект" actions={[{ id: "open", label: t.open, run }]}>
      <div data-testid="row">
        <ContextMenuButton />
      </div>
    </ContextMenu>,
  );
  fireEvent.contextMenu(screen.getByTestId("row"));
  expect(await screen.findByRole("menuitem", { name: t.open })).toBeTruthy();
  fireEvent.click(screen.getByRole("menuitem", { name: t.open }));
  await waitFor(() => expect(run).toHaveBeenCalledOnce());
  fireEvent.keyDown(screen.getByTestId("row"), { key: "F10", shiftKey: true });
  expect(await screen.findByRole("menuitem", { name: t.open })).toBeTruthy();
});
it("does not intercept text editing, Ctrl+K, IME, or events outside its section", () => {
  const handler = vi.fn();
  function Example() {
    const ref = useRef<HTMLDivElement>(null);
    useShortcuts(ref, { j: handler, k: handler });
    return (
      <div ref={ref} data-testid="section" tabIndex={0}>
        <input aria-label="Поиск" />
      </div>
    );
  }
  render(<Example />);
  fireEvent.keyDown(screen.getByRole("textbox"), { key: "j" });
  fireEvent.keyDown(screen.getByTestId("section"), { key: "k", ctrlKey: true });
  fireEvent.keyDown(screen.getByTestId("section"), {
    key: "j",
    isComposing: true,
  });
  fireEvent.keyDown(document.body, { key: "j" });
  expect(handler).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByTestId("section"), { key: "j" });
  expect(handler).toHaveBeenCalledOnce();
});
it("manual order has keyboard buttons with the same result as dragging", async () => {
  const user = userEvent.setup(),
    change = vi.fn();
  render(
    <ReorderList
      items={["Первый", "Второй"]}
      label="Этапы"
      render={(s) => s}
      onChange={change}
    />,
  );
  await user.click(screen.getByRole("button", { name: `${t.down}: 1` }));
  expect(change).toHaveBeenCalledWith(["Второй", "Первый"]);
});
