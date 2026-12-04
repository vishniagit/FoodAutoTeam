import { lastMonth, previousMonths, validMonths } from "./model";

export type FinanceNavigation = {tab:string;months:string[]};
export function restoreFinanceNavigation(saved: string | null, params: URLSearchParams, tabs: string[]): FinanceNavigation {
  let previous: Partial<FinanceNavigation> = {};
  try { previous = JSON.parse(saved ?? "{}"); } catch { /* Use defaults for an obsolete saved value. */ }
  const requested=params.get("tab"), month=params.get("month") ?? params.get("period")?.split(":").at(-1)?.slice(0,7);
  const requestedMonths = (params.get("months") ?? "").split(",");
  const tab=requested && tabs.includes(requested) ? requested : previous?.tab && tabs.includes(previous.tab) ? previous.tab : "pnl";
  const months=month && validMonths([month]) ? [month] : validMonths(requestedMonths) ? requestedMonths : Array.isArray(previous?.months) && validMonths(previous.months) ? previous.months : previousMonths(lastMonth(),2);
  return {tab,months:[...months].sort()};
}
