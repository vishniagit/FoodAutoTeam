import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccentOptions } from "./AccentOptions";
import { copy3 } from "../i18n/iteration3";

afterEach(cleanup);

it("exposes all eight palettes with accessible selection and change", () => {
  const change = vi.fn();
  const { rerender } = render(<AccentOptions value="teal" onChange={change} />);
  expect(screen.getAllByRole("button")).toHaveLength(8);
  expect(screen.getByRole("button", { name: copy3.accents.teal }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: copy3.accents.blue }));
  expect(change).toHaveBeenCalledWith("blue");
  rerender(<AccentOptions value="blue" onChange={change} />);
  expect(screen.getByRole("button", { name: copy3.accents.blue }).getAttribute("aria-pressed")).toBe("true");
});
