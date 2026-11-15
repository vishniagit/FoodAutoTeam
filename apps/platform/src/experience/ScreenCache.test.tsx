import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Dialog } from "../ui/overlays";
import { ScreenCache } from "./ScreenCache";
afterEach(cleanup);
function Counter() {
  const [n, set] = useState(0);
  return <button onClick={() => set(n + 1)}>Счётчик: {n}</button>;
}
it("retains local screen state on Back and removes the old session's cached screens", async () => {
  const user = userEvent.setup();
  const view = render(
    <ScreenCache identity="head" screen="/home">
      <Counter />
    </ScreenCache>,
  );
  await user.click(screen.getByRole("button", { name: "Счётчик: 0" }));
  view.rerender(
    <ScreenCache identity="head" screen="/sales">
      <p>Продажи</p>
    </ScreenCache>,
  );
  expect(screen.queryByRole("button", { name: "Счётчик: 1" })).toBeNull();
  view.rerender(
    <ScreenCache identity="head" screen="/home">
      <Counter />
    </ScreenCache>,
  );
  expect(screen.getByRole("button", { name: "Счётчик: 1" })).toBeTruthy();
  view.rerender(
    <ScreenCache identity="designer" screen="/home">
      <Counter />
    </ScreenCache>,
  );
  expect(screen.getByRole("button", { name: "Счётчик: 0" })).toBeTruthy();
});
it("hides a cached screen's portal so its dialog cannot cover the next section", () => {
  const view = render(
    <ScreenCache identity="head" screen="/home">
      <Dialog
        open
        onOpenChange={() => {}}
        title="Карточка"
        description="Детали"
      >
        <p>Текст</p>
      </Dialog>
    </ScreenCache>,
  );
  expect(screen.getByRole("dialog", { name: "Карточка" })).toBeTruthy();
  view.rerender(
    <ScreenCache identity="head" screen="/sales">
      <p>Продажи</p>
    </ScreenCache>,
  );
  expect(screen.queryByRole("dialog", { name: "Карточка" })).toBeNull();
});
