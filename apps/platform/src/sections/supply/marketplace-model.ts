import { numeric, rows, text, type Row } from "../../ui/Operations";

export type MarketplaceProvider = "all" | "wb" | "ozon" | "ym";
export type MarketplaceGroup = "products" | "regions" | "warehouses";
export const marketplaceGroups: MarketplaceGroup[] = ["warehouses", "regions", "products"];

export function marketplaceProvider(value: string | null | undefined): MarketplaceProvider {
  return value === "wb" || value === "ozon" || value === "ym" ? value : "all";
}
export function marketplaceGroup(value: string | null | undefined): MarketplaceGroup {
  return value === "regions" || value === "warehouses" ? value : "products";
}

const days = (available: unknown, daily: unknown) => {
  const a = numeric(available),
    d = numeric(daily);
  return a === null || d === null || d <= 0 ? null : Math.round(a / d);
};

/** One row per product × marketplace; every metric of the former WB and Ozon tabs is kept. */
export function marketplaceRows({ wb, ozon, ym }: { wb: Row[]; ozon: Row[]; ym: Row[] }): Row[] {
  return [
    ...wb.map((r) => ({
      ...r,
      id: `wb:${text(r.id)}:${text(r.nm_id, "")}`,
      sku_id: r.id,
      provider: "wb",
      stock: r.stock,
      incoming: null,
      incoming_reason: "WB не передаёт поставки в пути в этом источнике",
      to_buyers: r.to_buyers,
      returning: r.returning,
      sold_mp: r.sold_wb,
      sold_own: r.sold_own,
      daily: r.daily,
      days: r.cover_days,
      ship: r.ship,
      deficit: null,
      status_label: r.availability_label,
    })),
    ...ozon.map((r) => {
      const clusters = rows(r.clusters);
      const deficit = clusters.filter((c) => c.deficit === true).map((c) => text(c.cluster));
      return {
        ...r,
        id: `ozon:${text(r.id)}:${text(r.external_sku, "")}`,
        sku_id: r.id,
        provider: "ozon",
        stock: r.available,
        incoming: r.incoming,
        to_buyers: null,
        returning: null,
        sold_mp: null,
        sold_own: null,
        daily: r.daily,
        days: days(r.available, r.daily),
        ship: r.ship,
        deficit: deficit.length ? deficit.join(", ") : null,
        status_label: deficit.length ? null : "в норме",
      };
    }),
    ...ym.map((r) => ({
      ...r,
      id: `ym:${text(r.id)}`,
      sku_id: r.id,
      provider: "ym",
      stock: r.available,
      incoming: null,
      to_buyers: null,
      returning: null,
      sold_mp: null,
      sold_own: null,
      daily: r.daily,
      days: r.days ?? days(r.available, r.daily),
      ship: null,
      ship_reason: "Для ЯМ план поставок не рассчитывается",
      deficit: rows(r.deficit_regions).length ? rows(r.deficit_regions).map((v) => text(v)).join(", ") : null,
      status_label: r.stale === true ? "снимок устарел" : null,
    })),
  ];
}

/** Ozon product × region (former «Ozon по регионам»), deficit included. */
export function regionRowsU22(items: Row[]): Row[] {
  return items.flatMap((r) =>
    rows(r.clusters).map((c) => ({
      ...r,
      ...c,
      sku_id: r.id,
      provider: "ozon",
      id: `${text(r.id)}:${text(r.external_sku)}:${text(c.cluster)}`,
    })),
  );
}

/** Product × storage place from the stock snapshot: WB total, Ozon cluster, ЯМ warehouse. */
export function warehouseRows(products: Row[]): Row[] {
  return products.flatMap((p) => {
    const places = rows(p.regions);
    const status = p.stale === true ? "снимок устарел" : rows(p.deficit_regions).length ? "есть дефицит" : null;
    return (places.length ? places : [{ name: p.top_region ?? "—", available: p.available }]).map((place) => ({
      ...p,
      sku_id: p.id,
      id: `${text(p.provider)}:${text(p.id)}:${text(place.name)}`,
      warehouse: text(place.name, "—"),
      available: place.available,
      // A product's sales pace is not split by place: days only when the stock sits in one place.
      days: places.length <= 1 ? days(place.available, p.daily) : null,
      status_label: text(place.grade_label, "") || status,
    }));
  });
}
