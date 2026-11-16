import { useState } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { Checkbox } from "./primitives";

afterEach(cleanup);

it("the visible label and Space toggle the same checkbox once", async () => {
  function Form() {
    const [checked, setChecked] = useState(false);
    return <Checkbox label="Плановый платёж" checked={checked} onChange={setChecked} showLabel />;
  }
  const user = userEvent.setup();
  render(<Form />);
  const checkbox = screen.getByRole("checkbox", { name: "Плановый платёж" });
  await user.click(screen.getByText("Плановый платёж"));
  expect(checkbox.getAttribute("aria-checked")).toBe("true");
  checkbox.focus();
  await user.keyboard(" ");
  expect(checkbox.getAttribute("aria-checked")).toBe("false");
});
