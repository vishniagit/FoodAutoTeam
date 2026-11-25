import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import PlatformGuide, { rich } from "./PlatformGuide";
import { guideSteps, visibleSteps } from "./guide-content";
import { availableTabs } from "./model";
import { canonicalSectionAddress, sectionTabs } from "../../experience/section-routing";

afterEach(cleanup);
const all: import("../../shell/model").Me["sections"] = ["home", "tasks", "products", "sales", "feedback", "supply", "finance", "settings", "new-products", "team", "autopilot"];

describe("Настройки → Инструкция", () => {
  it("вкладка доступна любой роли", () => {
    expect(availableTabs({ roles: ["viewer"], permissions: [] })).toContain("guide");
    expect(availableTabs({ roles: ["head"], permissions: ["team.write"] })).toContain("guide");
  });
  it("руководитель видит все шаги, дизайнер — только свои разделы и без настроек руководителя", () => {
    expect(visibleSteps(all, ["head"]).map((s) => s.id)).toEqual(guideSteps.map((s) => s.id));
    const designer = visibleSteps(["home", "products"], ["designer"]).map((s) => s.id);
    expect(designer).toContain("products");
    expect(designer).toContain("start");
    expect(designer).not.toContain("finance");
    expect(designer).not.toContain("manager");
  });
  it("у каждого шага есть заголовок и текст, ссылки ведут внутрь платформы", () => {
    for (const step of guideSteps) {
      expect(step.title.length).toBeGreaterThan(3);
      expect(step.blocks.length).toBeGreaterThan(0);
      if (step.link) expect(step.link.href.startsWith("/")).toBe(true);
    }
  });
  it("показывает содержание, шаги и ссылку на раздел", () => {
    render(<PlatformGuide me={{ sections: all, roles: ["head"] }} />);
    expect(screen.getByRole("navigation", { name: "Содержание" })).toBeTruthy();
    expect(screen.getAllByText("Шаг 2. Товары").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "Открыть раздел: Товары" }).getAttribute("href")).toBe("/products");
    expect(screen.getAllByRole("table").length).toBeGreaterThan(3);
  });
  it("адрес /settings?tab=guide не переписывается на другую вкладку", () => {
    expect(sectionTabs.settings).toContain("guide");
    const fixed = canonicalSectionAddress("/settings?tab=guide");
    expect(fixed === null || fixed.includes("tab=guide")).toBe(true);
  });
  it("выделяет жирным только отмеченное", () => {
    const { container } = render(<p>{rich("**Товары → Реестр.** Поиск")}</p>);
    expect(container.querySelector("strong")?.textContent).toBe("Товары → Реестр.");
    expect(container.textContent).toBe("Товары → Реестр. Поиск");
  });
});
