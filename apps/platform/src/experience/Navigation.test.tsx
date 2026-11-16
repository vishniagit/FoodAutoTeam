import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ScreenAddress } from "./address";
import { useScreenState } from "./Navigation";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});
function Probe({ name = "tab", prefer }: { name?: string; prefer?: boolean }) {
  const [tab, setTab] = useScreenState(
    name,
    (params) => params.get("tab") || "people",
    prefer,
  );
  return (
    <>
      <output>{tab}</output>
      <button onClick={() => setTab("people")}>People</button>
    </>
  );
}
it("opens an explicit legacy destination above a remembered tab, then permits tab changes", () => {
  const address = "/team?tab=workload";
  sessionStorage.setItem(
    `slimteam:p23:lab:lab:${address}:tab`,
    JSON.stringify("knowledge"),
  );
  render(
    <ScreenAddress.Provider value={address}>
      <Probe />
    </ScreenAddress.Provider>,
  );
  expect(screen.getByRole("status").textContent).toBe("workload");
  fireEvent.click(screen.getByRole("button"));
  expect(screen.getByRole("status").textContent).toBe("people");
});
it("keeps a remembered tab on ordinary section navigation", () => {
  sessionStorage.setItem(
    "slimteam:p23:lab:lab:/team:tab",
    JSON.stringify("knowledge"),
  );
  render(
    <ScreenAddress.Provider value="/team">
      <Probe />
    </ScreenAddress.Provider>,
  );
  expect(screen.getByRole("status").textContent).toBe("knowledge");
});
it("can give an explicit tasks view priority over remembered filters", () => {
  const address = "/tasks?tab=list";
  sessionStorage.setItem(
    `slimteam:p23:lab:lab:${address}:filters`,
    JSON.stringify("kanban"),
  );
  render(
    <ScreenAddress.Provider value={address}>
      <Probe name="filters" prefer />
    </ScreenAddress.Provider>,
  );
  expect(screen.getByRole("status").textContent).toBe("list");
});
