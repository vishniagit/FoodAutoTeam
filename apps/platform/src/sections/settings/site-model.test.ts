import { describe, expect, it } from "vitest";
import { canonicalSectionAddress } from "../../experience/section-routing";
import { availableTabs } from "./model";
import {
  browserKey,
  allowsScope,
  clientDraft,
  presetProducts,
  splitIPs,
  tildaBlock,
  type SiteProductRow,
} from "./site-model";

const browser = "stp_" + "A".repeat(40);
const server = "sts_" + "B".repeat(40);

describe("Сайт и API", () => {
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
    const route = "/settings?tab=site";
    expect(canonicalSectionAddress(route) ?? route).toBe(route);
  });

  it("выдаёт разные значения по умолчанию для сайта и для сервера", () => {
    const options = {
      origins: ["https://slimteam.ru"],
      rates: { browser: 600, server: 120, feed: 30 },
    };
    expect(clientDraft(options, "browser")).toMatchObject({
      rate_per_minute: 600,
      origins: options.origins,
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

  it("подставляет в исходник Tilda только ключ сайта", () => {
    expect(browserKey(browser)).toBe(true);
    expect(browserKey(server)).toBe(false);
    const block = tildaBlock("https://platform.slimteam.ru", browser);
    expect(block).toContain('base: "https://platform.slimteam.ru"');
    expect(block).toContain(browser);
    expect(block).not.toContain("__SITE_API_KEY__");
    expect(tildaBlock("https://platform.slimteam.ru", server)).not.toContain(
      server,
    );
    expect(block).toContain("textContent");
    expect(() =>
      tildaBlock("https://platform.slimteam.ru/path", browser),
    ).toThrow();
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
