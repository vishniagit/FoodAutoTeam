import { describe, expect, it } from "vitest";
import { canonicalSectionAddress } from "../../experience/section-routing";
import { availableTabs } from "./model";
import {
  allowsScope,
  clientDraft,
  presetProducts,
  splitIPs,
  showUnusedKeyNotice,
  type SiteProductRow,
} from "./site-model";

describe("Интернет-магазин и API", () => {
  it("использует право просмотра и сохраняет адрес вкладки", () => {
    expect(
      availableTabs({
        roles: ["marketplace_manager"],
        permissions: ["site.read"],
      }),
    ).toContain("site");
    expect(
      availableTabs({ roles: ["designer"], permissions: ["catalog.read"] }),
    ).not.toContain("site");
    for (const pane of ["", "access", "shop", "products", "categories", "facts", "reviews", "brand"]) {
      const route = `/settings?tab=site${pane ? `&sitePane=${pane}` : ""}`;
      expect(canonicalSectionAddress(route) ?? route).toBe(route);
    }
  });

  it("заполняет разделы и лимиты по типу и оставляет адреса пустыми", () => {
    const options = {
      rates: { browser: 600, server: 120, feed: 30 },
    };
    expect(clientDraft(options, "browser")).toMatchObject({
      rate_per_minute: 600,
      origins: [],
      scopes: ["catalog", "prices", "availability"],
    });
    expect(clientDraft(options, "server")).toMatchObject({
      rate_per_minute: 120,
      origins: [],
      scopes: ["catalog"],
    });
    expect(clientDraft(options, "feed")).toMatchObject({
      origins: [],
      allowed_ips: [],
      rate_per_minute: 30,
      scopes: ["nomenclature", "prices", "fulfillment"],
    });
    expect(allowsScope("browser", "nomenclature")).toBe(false);
    expect(allowsScope("browser", "fulfillment")).toBe(false);
    expect(allowsScope("feed", "stock")).toBe(false);
    expect(allowsScope("server", "fulfillment")).toBe(true);
    expect(splitIPs("192.0.2.1, 2001:db8::/32\n192.0.2.1")).toEqual([
      "192.0.2.1",
      "2001:db8::/32",
    ]);
  });

  it("помечает только действующие прежние ключи витрины с неделей простоя", () => {
    const now = Date.parse("2026-11-29T12:00:00Z");
    const row = {
      name: "Витрина \u0074ILDA",
      purpose: "site" as const,
      created_at: "2026-11-01T12:00:00Z",
      last_used_at: "2026-11-22T12:00:00Z",
      revoked_at: null,
    };
    expect(showUnusedKeyNotice(row, now)).toBe(true);
    expect(showUnusedKeyNotice({ ...row, last_used_at: null }, now)).toBe(true);
    expect(showUnusedKeyNotice(row, now - 1)).toBe(false);
    expect(showUnusedKeyNotice({ ...row, purpose: "shop" }, now)).toBe(false);
    expect(showUnusedKeyNotice({ ...row, name: "Другая витрина" }, now)).toBe(false);
    expect(showUnusedKeyNotice({ ...row, revoked_at: row.last_used_at }, now)).toBe(false);
    expect(showUnusedKeyNotice({ ...row, last_used_at: null, created_at: "2026-11-28T12:00:00Z" }, now)).toBe(false);
  });

  it("в массовый предпросмотр входят только активные товары с карточками", () => {
    const rows: SiteProductRow[] = [
      { id: "active", status: "active", published: false, providers: ["wb"] },
      { id: "already", status: "active", published: true, providers: ["ozon"] },
      { id: "paused", status: "paused", published: false, providers: ["ym"] },
      { id: "no-cards", status: "active", published: false, providers: [] },
    ].map((row) => ({
      ...row,
      providers: row.providers as SiteProductRow["providers"],
      name: row.id,
      code: row.id,
      version: 0,
      sort: 0,
      tags: [],
      photo_url: null,
    }));
    expect(presetProducts(rows).map((row) => row.id)).toEqual(["active"]);
  });
});
