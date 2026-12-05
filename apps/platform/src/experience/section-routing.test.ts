import { describe, expect, it } from "vitest";
import { canonicalSectionAddress, sectionTabs } from "./section-routing";

describe.each(Object.entries(sectionTabs))(
  "%s section routes",
  (section, tabs) => {
    it("keeps the default and every known query tab", () => {
      expect(canonicalSectionAddress(`/${section}`)).toBeNull();
      for (const tab of tabs)
        expect(canonicalSectionAddress(`/${section}?tab=${tab}`)).toBeNull();
    });
    it("replaces unknown query tabs and preserves other context", () => {
      expect(
        canonicalSectionAddress(
          `/${section}?tab=removed&period=2026-10#content`,
        ),
      ).toBe(`/${section}?tab=${tabs[0]}&period=2026-10#content`);
    });
    it("redirects every known path tab to its query address without a loop", () => {
      for (const tab of tabs) {
        const next = canonicalSectionAddress(`/${section}/${tab}`);
        expect(next).toBe(`/${section}?tab=${tab}`);
        expect(canonicalSectionAddress(next!)).toBeNull();
      }
    });
    if (!["products", "team", "tasks", "tables", "reports"].includes(section))
      it("redirects unknown path tabs to the default", () => {
        expect(canonicalSectionAddress(`/${section}/removed`)).toBe(
          `/${section}?tab=${tabs[0]}`,
        );
      });
  },
);

it.each([
  ["/products/editor", "/editor?mode=images"],
  ["/products/editor?sku=sku-1&tab=content", "/editor?sku=sku-1&mode=images"],
  ["/products/content", "/products?tab=registry"],
  ["/products/quality", "/products?tab=matching"],
  ["/new-products?tab=packaging&sku=sku-1", "/editor?tab=packaging&sku=sku-1"],
  ["/team/workload", "/team?tab=workload"],
  ["/products?tab=quality", "/products?tab=matching"],
  ["/sales/reviews/questions", "/feedback?tab=feed&kind=question"],
  ["/sales/prices/index", "/sales?tab=prices"],
  ["/finance/calculations/costs", "/finance?tab=costs"],
  ["/settings?tab=guide#guide-manager", "/help?section=platform-guide#guide-manager"],
  ["/settings/guide", "/help?section=platform-guide"],
  ["/settings?tab=sessions", "/settings?tab=profile#settings-sessions"],
  ["/settings/sessions", "/settings?tab=profile#settings-sessions"],
  ["/settings?tab=automation", "/autopilot?tab=rules"],
  ["/settings/access", "/settings?tab=users"],
])("normalises legacy link %s", (from, to) => {
  expect(canonicalSectionAddress(from)).toBe(to);
  expect(canonicalSectionAddress(to)).toBeNull();
});

it.each([
  "/products/sku-123?tab=content",
  "/products/sku-123?tab=sales&period=2026-10",
  "/team/document-123",
  "/tasks/task-123",
  "/tables/system%3Asales",
  "/reports/report-123",
  "/lab/screens/sales",
  "/toString",
  "/__proto__",
])("preserves object and other addresses: %s", (href) => {
  expect(canonicalSectionAddress(href)).toBeNull();
});

describe("U22 merged marketplace stock tab", () => {
  it("opens the former WB and Ozon tabs with the right switch state", () => {
    expect(canonicalSectionAddress("/supply?tab=wb")).toBe(
      "/supply?tab=marketplace&provider=wb&group=products",
    );
    expect(canonicalSectionAddress("/supply?tab=regions&days=28")).toBe(
      "/supply?tab=marketplace&days=28&provider=ozon&group=regions",
    );
    expect(canonicalSectionAddress("/supply/ozon")).toBe(
      "/supply?tab=marketplace&provider=ozon&group=regions",
    );
    expect(canonicalSectionAddress("/supply/wb")).toBe(
      "/supply?tab=marketplace&provider=wb&group=products",
    );
    expect(
      canonicalSectionAddress("/supply?tab=marketplace&provider=wb&group=products"),
    ).toBeNull();
  });
});
