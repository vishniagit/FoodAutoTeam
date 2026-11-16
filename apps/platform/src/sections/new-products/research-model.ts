import { numeric } from "../../ui/Operations";
import { record, str, type Row } from "./model";
export type ResearchFilters = {
  q: string;
  category: string;
  provider: string;
  sort: string;
};
export const initialFilters: ResearchFilters = {
  q: "",
  category: "all",
  provider: "all",
  sort: "title",
};
export function filterResearch(items: Row[], f: ResearchFilters): Row[] {
  const words = f.q.trim().toLocaleLowerCase("ru").split(/\s+/).filter(Boolean);
  const price = (r: Row) => numeric(record(r.latest).price ?? r.price_min);
  return items
    .filter(
      (r) =>
        (f.category === "all" || r.category === f.category) &&
        (f.provider === "all" || r.provider === f.provider) &&
        words.every((w) =>
          [r.name, r.category, r.seller, r.summary]
            .map((v) => str(v, ""))
            .join(" ")
            .toLocaleLowerCase("ru")
            .includes(w),
        ),
    )
    .sort((a, b) => {
      if (f.sort === "priceUp" || f.sort === "priceDown") {
        const av = price(a),
          bv = price(b);
        if (av === null || bv === null)
          return av === bv
            ? str(a.id).localeCompare(str(b.id))
            : av === null
              ? 1
              : -1;
        if (av !== bv) return (av - bv) * (f.sort === "priceDown" ? -1 : 1);
      }
      if (f.sort === "newest") {
        const at =
          Date.parse(str(record(a.latest).observed_at ?? a.created_at, "")) ||
          0;
        const bt =
          Date.parse(str(record(b.latest).observed_at ?? b.created_at, "")) ||
          0;
        if (at !== bt) return bt - at;
      }
      return (
        str(a.seller ?? a.name ?? a.category).localeCompare(
          str(b.seller ?? b.name ?? b.category),
          "ru",
        ) || str(a.id).localeCompare(str(b.id))
      );
    });
}
export function designActions(
  status: string,
  permissions: string[],
  roles: string[],
) {
  if (!permissions.includes("design.write")) return [];
  if (["draft", "rejected"].includes(status)) return ["submit"] as const;
  return status === "review" &&
    roles.some((r) => ["head", "admin", "product_manager"].includes(r))
    ? (["approve", "reject"] as const)
    : [];
}
export function toggleComparison(ids: string[], id: string): string[] {
  return ids.includes(id)
    ? ids.filter((v) => v !== id)
    : ids.length < 3
      ? [...ids, id]
      : ids;
}
