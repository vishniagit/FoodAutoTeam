import { sectionTabs } from "../experience/section-routing";
import {
  availableTabs as settingsTabs,
} from "../sections/settings/model";
import {
  availableTabs as supplyTabs,
  type Tab as SupplyTab,
} from "../sections/supply/model";
import type { Me } from "../shell/model";
import { articles, type ArticleId } from "./articles";
import type { Topic } from "./article";

export function canOpenTopic(section: string, topic: Topic, me: Me) {
  const has = (permission: string) => me.permissions.includes(permission);
  if (section === "settings")
    return ["guide", "sessions"].includes(topic.id) || settingsTabs(me).some((tab) => tab === topic.id);
  if (section === "supply")
    return (
      supplyTabs(me).includes(topic.id as SupplyTab) ||
      ([
        "shipments",
        "conditions",
        "parameters",
        "risks",
        "quarantine",
        "issues",
      ].includes(topic.id) &&
        has("procurement.read")) ||
      (topic.id === "conditions" &&
        has("suppliers.read") &&
        has("catalog.read"))
    );
  if (section === "sales") {
    if (topic.id === "ads") return has("sales.read") || has("marketing.read");
    return (
      has("sales.read") &&
      (topic.id !== "elasticity" || has("finance.read")) &&
      (topic.id !== "marketplaces" || has("marketplace_reports.read"))
    );
  }
  if (section === "marketing" && topic.id === "campaigns")
    return has("sales.read");
  if (section === "reports" && topic.id === "marketplaces")
    return has("marketplace_reports.read");
  if (section === "insights" && topic.id === "seo") return has("sales.read");
  if (["editor", "new-products"].includes(section) && topic.id === "packaging")
    return has("design.read");
  if (section === "new-products")
    return topic.id === "committee"
      ? has("committee.read")
      : has("ideas.read") ||
          (topic.id === "samples" && has("supplier_research.manage"));
  if (section === "products" && topic.id === "documents")
    return has("compliance.read");
  return true;
}

export function helpTopic(section: string, address: string, me: Me) {
  const url = new URL(address, "https://platform.invalid");
  const requested = url.searchParams.get("tab");
  if (
    section === "products" &&
    url.pathname !== "/products" &&
    requested !== "audit"
  )
    return { section, tab: "registry" };
  if (
    section === "sales" &&
    requested === "ads" &&
    me.permissions.includes("marketing.read")
  ) {
    const marketing = url.searchParams.get("marketing") ?? "calendar";
    return marketing === "campaigns"
      ? { section: "advertising", tab: "overview" }
      : { section: "marketing", tab: marketing };
  }
  if (section === "sales" && requested === "ads")
    return { section: "advertising", tab: "overview" };
  if (section === "tasks") {
    const view =
      url.searchParams.get("view") ?? requested ?? me.prefs.tasks?.view;
    return {
      section,
      tab:
        view &&
        sectionTabs.tasks.includes(view as (typeof sectionTabs.tasks)[number])
          ? view
          : "list",
    };
  }
  if (section === "settings" && requested === "site" && me.permissions.includes("site.read")) {
    return { section: "site-api", tab: url.searchParams.get("sitePane") === "shop" ? "shop" : "site" };
  }
  if (section === "settings" && !requested) return { section, tab: "profile" };
  if (section === "finance" && !requested) {
    try {
      const saved = JSON.parse(
        sessionStorage.getItem(
          `slimteam:finance-navigation:${me.tenant_id}:${me.id}`,
        ) ?? "{}",
      );
      if (sectionTabs.finance.includes(saved?.tab))
        return { section, tab: saved.tab as string };
    } catch {
      /* Use the first allowed topic when storage is unavailable. */
    }
  }
  const topics = articles[section as ArticleId]?.topics?.filter((topic) =>
    canOpenTopic(section, topic, me),
  );
  return {
    section,
    tab: topics?.find((topic) => topic.id === requested)?.id ?? topics?.[0]?.id,
  };
}

/** Some screens keep the selected tab in local UI state rather than the address. */
export function activeHelpTopic(
  section: string,
  address: string,
  me: Me,
  screen: Element | null,
) {
  const marketing =
    section === "sales" &&
    screen
      ?.querySelector("[data-help-marketing]")
      ?.getAttribute("data-help-marketing");
  if (marketing === "campaigns")
    return { section: "advertising", tab: "overview" };
  if (marketing) return { section: "marketing", tab: marketing };

  const url = new URL(address, "https://platform.invalid");
  const allowed = articles[section as ArticleId]?.topics;
  for (const button of screen?.querySelectorAll<HTMLElement>(
    '[role="tab"][aria-selected="true"][data-tab]',
  ) ?? []) {
    const tab = button.dataset.tab;
    if (
      button.getClientRects().length &&
      allowed?.some(
        (item) => item.id === tab && canOpenTopic(section, item, me),
      )
    ) {
      url.searchParams.set("tab", tab!);
      break;
    }
  }
  return helpTopic(section, url.href, me);
}
