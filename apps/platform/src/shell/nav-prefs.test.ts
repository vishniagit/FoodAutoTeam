import { expect, it } from "vitest";
import { navPins, panelWidth } from "./nav-prefs";
import type { Prefs } from "./model";
it("limits both old pinned sections and new object pins to eight, preserving order", () => {
  const sections = [
    "home",
    "tasks",
    "products",
    "sales",
    "supply",
    "feedback",
    "finance",
    "team",
    "autopilot",
    "settings",
  ];
  expect(
    navPins({ pinned_sections: sections } as unknown as Prefs).map(
      (pin) => pin.id,
    ),
  ).toEqual(sections.slice(0, 8));
  const pins = sections.map((id) => ({
    id,
    section: id,
    title: id,
    path: `/${id}`,
  }));
  expect(navPins({ nav_pins: pins } as unknown as Prefs)).toEqual(
    pins.slice(0, 8),
  );
});
it("ignores malformed and external persisted pin destinations", () => {
  expect(
    navPins({
      nav_pins: [
        null,
        {
          id: "evil",
          title: "Внешняя ссылка",
          section: "reports",
          path: "//evil.invalid",
        },
        { id: "ok", title: "Отчёт", section: "reports", path: "/reports/one" },
      ],
    } as unknown as Prefs),
  ).toEqual([
    { id: "ok", title: "Отчёт", section: "reports", path: "/reports/one" },
  ]);
});
it("bounds persisted panel widths and recovers invalid values", () => {
  expect([
    panelWidth(-10),
    panelWidth(1000),
    panelWidth(undefined),
    panelWidth(NaN),
  ]).toEqual([360, 720, 440, 440]);
});
