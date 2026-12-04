import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import PlatformGuide, { rich } from "./PlatformGuide";
import { guideSteps, visibleSteps } from "./guide-content";
import { canonicalSectionAddress } from "../../experience/section-routing";

afterEach(cleanup);
const all: import("../../shell/model").Me["sections"] = ["home", "tasks", "products", "sales", "feedback", "supply", "finance", "settings", "new-products", "team", "autopilot"];

describe("Инструкция по платформе", () => {
  it("базовые главы доступны любой роли", () => {
    expect(visibleSteps([], ["viewer"]).map(({ id }) => id)).toEqual(expect.arrayContaining(["start", "glossary"]));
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
  it("переадресует старую ссылку на инструкцию с сохранением главы", () => {
    expect(canonicalSectionAddress("/settings?tab=guide#guide-manager"))
      .toBe("/help?section=platform-guide#guide-manager");
  });
  it("выделяет жирным только отмеченное", () => {
    const { container } = render(<p>{rich("**Товары → Реестр.** Поиск")}</p>);
    expect(container.querySelector("strong")?.textContent).toBe("Товары → Реестр.");
    expect(container.textContent).toBe("Товары → Реестр. Поиск");
  });
});
