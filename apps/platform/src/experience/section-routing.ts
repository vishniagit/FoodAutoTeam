/** Section addresses are normalised before any screen can request its data. */
export const platformGuideAddress = "/help?section=platform-guide";

export const sectionTabs = {
  products: ["registry", "audit", "matching", "matrix", "documents", "import"],
  tasks: ["list", "kanban", "calendar"],
  tables: ["all", "own", "shared", "system"],
  reports: ["saved", "builder", "dashboards", "marketplaces"],
  insights: ["changes", "analyses", "anomalies", "seo"],
  sales: [
    "overview",
    "trends",
    "abc",
    "elasticity",
    "geo",
    "funnel",
    "prices",
    "ads",
    "marketplaces",
    "signals",
  ],
  supply: [
    "replenishment",
    "stock",
    "warehouse",
    "fulfillment",
    "marketplace",
    "stuck",
    "turnover",
    "orders",
    "suppliers",
    "lots",
    "shipments",
    "conditions",
    "parameters",
    "risks",
    "quarantine",
    "issues",
  ],
  finance: [
    "pnl",
    "close",
    "expenses",
    "calendar",
    "structure",
    "unit",
    "payouts",
    "costs",
    "marketplace",
    "reconciliation",
    "requests",
    "supplier",
    "lots",
    "budget",
    "calculations",
    "source",
  ],
  team: ["people", "workload", "processes", "knowledge", "chats"],
  "new-products": ["funnel", "research", "samples", "launch", "committee"],
  settings: [
    "profile",
    "import",
    "dictionaries",
    "roles",
    "site",
    "external-access",
    "fields",
    "task-types",
    "users",
    "integrations",
    "synchronizations",
    "onec",
    "notifications",
    "audit",
    "ai",
    "calendar",
    "system",
    "attention",
    "calculations",
    "assortment-committee",
  ],
  autopilot: ["rules", "queue", "journal", "task-rules", "automations"],
  feedback: ["feed", "insights", "templates"],
  factory: ["wizard", "queue"],
  editor: ["editor", "packaging"],
} as const;

const aliases: Record<
  string,
  { section?: string; tab: string; kind?: string; params?: Record<string, string> }
> = {
  "insights/proposals": { tab: "analyses" },
  "products/content": { tab: "registry" },
  "products/quality": { tab: "matching" },
  "new-products/packaging": { section: "editor", tab: "packaging" },
  "sales/reviews": { section: "feedback", tab: "feed" },
  "sales/reviews/insights": { section: "feedback", tab: "insights" },
  "sales/reviews/questions": {
    section: "feedback",
    tab: "feed",
    kind: "question",
  },
  "sales/reviews/templates": { section: "feedback", tab: "templates" },
  "sales/prices/index": { tab: "prices" },
  // U22: «WB по складам» and «Ozon по регионам» became one tab with a marketplace switch.
  "supply/ozon": { tab: "marketplace", params: { provider: "ozon", group: "regions" } },
  "supply/regions": { tab: "marketplace", params: { provider: "ozon", group: "regions" } },
  "supply/wb": { tab: "marketplace", params: { provider: "wb", group: "products" } },
  "finance/wb": { tab: "marketplace" },
  "finance/wb-fees": { tab: "marketplace" },
  "finance/lot-costs": { tab: "lots" },
  "finance/supplier-payments": { tab: "supplier" },
  "finance/calculations/sources": { tab: "calculations" },
  "finance/calculations/costs": { tab: "costs" },
  "settings/access": { tab: "users" },
  "settings/automation": { section: "autopilot", tab: "rules" },
};

export function canonicalSectionAddress(href: string): string | null {
  const url = new URL(href, "https://platform.invalid");
  if (url.pathname === "/products/editor") {
    url.pathname = "/editor";
    url.searchParams.delete("tab");
    url.searchParams.set("mode", "images");
    return url.pathname + url.search + url.hash;
  }
  const legacySettings = url.pathname.match(/^\/settings\/(guide|sessions)\/?$/)?.[1]
    ?? (/^\/settings\/?$/.test(url.pathname) ? url.searchParams.get("tab") : null);
  if (legacySettings === "guide") {
    url.pathname = "/help";
    url.searchParams.delete("tab");
    url.searchParams.set("section", "platform-guide");
    return url.pathname + url.search + url.hash;
  }
  if (legacySettings === "sessions") {
    url.pathname = "/settings";
    url.searchParams.set("tab", "profile");
    url.hash = "settings-sessions";
    return url.pathname + url.search + url.hash;
  }
  const path = url.pathname.replace(/^\/|\/$/g, "");
  const [name, ...tail] = path.split("/");
  if (!Object.hasOwn(sectionTabs, name)) return null;
  const section = name as keyof typeof sectionTabs;
  const tabs: readonly string[] = sectionTabs[section];
  const key = tail.length ? path : `${name}/${url.searchParams.get("tab")}`;
  const alias = Object.hasOwn(aliases, key) ? aliases[key] : undefined;
  // These sections also have object addresses. Only reserved tab names redirect;
  // product details and knowledge documents keep their IDs and their own tabs.
  if (
    tail.length === 1 &&
    !alias &&
    ["products", "team", "tasks", "tables", "reports"].includes(section) &&
    !tabs.includes(tail.join("/"))
  )
    return null;
  const requested =
    alias?.tab ?? (tail.length ? tail.join("/") : url.searchParams.get("tab"));
  if (!requested) return null;
  const tab = tabs.includes(requested) || alias ? requested : tabs[0];
  url.pathname = "/" + (alias?.section ?? section);
  url.searchParams.set("tab", tab);
  if (alias?.kind) url.searchParams.set("kind", alias.kind);
  for (const [key, value] of Object.entries(alias?.params ?? {}))
    if (!url.searchParams.has(key) || key === "group") url.searchParams.set(key, value);
  const canonical = url.pathname + url.search + url.hash;
  return canonical === href ? null : canonical;
}
