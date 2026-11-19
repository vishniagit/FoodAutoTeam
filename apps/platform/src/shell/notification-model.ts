import type { components } from "../api/schema";
import { actionReturn, factoryReturn } from "./model";
export type Notice = components["schemas"]["InboxItem"];
export const notificationKey = ["platform", "notifications"] as const;
export const unreadLabel = (count: number) =>
  count > 99 ? "99+" : String(count);

/** Explicit legacy-to-platform mapping; never navigate to an external URL. */
export function notificationPath(href: string | null): string | null {
  if (
    !href ||
    !href.startsWith("/") ||
    href.startsWith("//") ||
    href.includes("\\")
  )
    return null;
  const url = new URL(href, "https://platform.invalid");
  const path = url.pathname;
  if (path === "/factory")
    return actionReturn(href) || factoryReturn(href) || "/factory";
  if (path === "/new-products" && url.searchParams.get("tab") === "committee" && url.searchParams.has("meeting")) {
    return `/new-products?${new URLSearchParams({ tab: "committee", meeting: url.searchParams.get("meeting")! })}`;
  }
  if (path === "/new-products" && url.searchParams.get("tab") === "committee" && url.searchParams.has("launch")) {
    const launch = url.searchParams.get("launch")!;
    const milestone = url.searchParams.get("milestone");
    return `/new-products?${new URLSearchParams({ tab: "committee", launch, ...(milestone ? { milestone } : {}) })}`;
  }
  if (path === "/tasks/approvals") return "/home";
  if (path === "/sales/reviews") return "/feedback";
  if (path.startsWith("/products/discovery")) return "/new-products";
  if (path === "/products/documents") return "/products";
  if (path.startsWith("/tools/team-digests")) return "/team";
  if (path.startsWith("/tools/forecast-quality")) return "/supply";
  if (path.startsWith("/tools/ai-gateway")) return "/settings/ai";
  if (path.startsWith("/finance/")) return "/finance";
  if (path.startsWith("/supply/")) return "/supply";
  if (path.startsWith("/mp-actions") || path.startsWith("/actions")) {
    const id = url.searchParams.get("id") || path.split("/")[2];
    return `/factory?${new URLSearchParams({ tab: "queue", ...(id ? { action: id } : {}) })}`;
  }
  return /^\/(home|tasks|products|feedback|factory|tables|reports|team|new-products|settings|autopilot)(\/[\w%:-]+)?$/.test(
    path,
  )
    ? path
    : null;
}

export function browserSettingKey(subject: string) {
  return `platform:notifications:${subject}`;
}
export function browserEnabled(subject: string) {
  try {
    return localStorage.getItem(browserSettingKey(subject)) === "on";
  } catch {
    return false;
  }
}
