import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { PurposeTabs, SectionPurpose, tabPurpose } from "./SectionPurpose";

describe("Назначения вкладок", () => {
  it("выбирает вкладку клавиатурой и скрывает вкладки без доступа", async () => {
    const groups = [
      { purpose: "input", tabs: ["edit", "private"] },
      { purpose: "report", tabs: ["read"] },
    ] as const;
    const labels = { edit: "Ввод", private: "Закрытая вкладка", read: "Сводка" };
    type Value = keyof typeof labels;
    function Screen() {
      const [tab, setTab] = useState<Value>("edit");
      return <>
        <SectionPurpose purpose={tabPurpose<Value>(groups, tab)} />
        <PurposeTabs groups={groups} labels={labels} allowed={["edit", "read"]}
          tab={tab} onChange={setTab} label="Вкладки">
          <p>{`Содержимое «${labels[tab]}»`}</p>
        </PurposeTabs>
      </>;
    }
    const user = userEvent.setup();
    render(<Screen />);
    const input = screen.getByRole("tab", { name: "Ввод" });
    expect(input.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tablist").querySelector('[data-purpose="input"]')?.contains(input)).toBe(true);
    expect(screen.queryByRole("tab", { name: "Закрытая вкладка" })).toBeNull();
    input.focus();
    await user.keyboard("{ArrowRight}{Enter}");
    expect(screen.getByRole("tab", { name: "Сводка" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tabpanel").textContent).toBe("Содержимое «Сводка»");
    expect(screen.getByText("Отчёт · только просмотр").tagName).toBe("SPAN");
  });
});
