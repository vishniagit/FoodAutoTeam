import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import type { Me } from "../shell/model";
import { ExperienceProvider, useExperience } from "./context";

vi.mock("../shell/preferences", () => {
  const update = () => {};
  return { usePrefs: () => ({ update, saving: false }) };
});
vi.mock("./Motion", () => ({ MotionPolicy: ({ children }: { children: ReactNode }) => children }));
afterEach(cleanup);
it("keeps cached links quiet on navigation, while propagating changed permissions", () => {
  let renders = 0;
  function Cell() {
    renders++;
    const experience = useExperience();
    return <span>{experience?.me.permissions.join(",")}</span>;
  }
  const me = { id: "person", permissions: ["catalog.read"], prefs: { reduced_motion: false } } as Me;
  const actions = { go: () => {}, inspect: () => {}, open: () => {}, dismiss: () => {} };
  const child = <Cell/>;
  const view = render(<ExperienceProvider me={me} address="/products" {...actions}>{child}</ExperienceProvider>);
  view.rerender(<ExperienceProvider me={me} address="/tasks" {...actions}>{child}</ExperienceProvider>);
  expect(renders).toBe(1);
  const restricted = { ...me, permissions: ["tasks.read"] };
  view.rerender(<ExperienceProvider me={restricted} address="/tasks" {...actions}>{child}</ExperienceProvider>);
  expect(screen.getByText("tasks.read")).toBeTruthy();
  expect(renders).toBe(2);
});
