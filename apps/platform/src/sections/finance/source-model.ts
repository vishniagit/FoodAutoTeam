/** Match a real journal category supplied by the server, never a P&L group. */
export function expenseCategory(
  key: string,
  label: string,
  categories: { code: string; name?: string; label?: string }[],
) {
  const code = key.startsWith("ledger_") ? key.slice(7) : key;
  return categories.find(
    (c) => c.code === code || (c.name ?? c.label) === label,
  )?.code;
}
export function sourceDestination(href: string, month: string, code = "") {
  if (!href.startsWith("/") || href.startsWith("//") || href.includes("\\"))
    return null;
  const url = new URL(href || "/", "https://platform.invalid");
  if (url.origin !== "https://platform.invalid") return null;
  if (url.pathname === "/finance/expenses")
    return `/finance?tab=expenses&month=${month}${["company_opex", "advertising", "fulfillment", "delivery", "interest"].includes(code) ? `&pnl=${code}` : ""}`;
  if (url.pathname === "/products/costs")
    return `/finance?tab=costs&month=${month}`;
  if (url.pathname === "/finance/requests")
    return `/finance?tab=requests&month=${month}`;
  if (url.pathname === "/finance")
    return ["sales", "returns"].includes(code)
      ? `/sales?period=${month}`
      : `/finance?tab=marketplace&month=${month}`;
  if (url.pathname === "/sales/report") return `/sales?period=${month}`;
  if (/^\/products\/[A-Za-z0-9_%:-]+$/.test(url.pathname))
    return `${url.pathname}?tab=economics&period=${month}`;
  return null;
}
