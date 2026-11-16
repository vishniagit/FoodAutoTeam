import type { components } from "../../api/schema";
export type Suggested = components["schemas"]["SuggestedExpense"];
export type Suggestion = components["schemas"]["ExpenseSuggestion"];
export function confident(items: Suggested[]) {
  return items.filter(
    (item) => item.suggestion && item.suggestion.confidence >= 0.9,
  );
}
export function defaultAccount(account: unknown, accounts: { code: string }[]) {
  return (
    accounts.find((a) => a.code === account)?.code ?? accounts[0]?.code ?? ""
  );
}
export function repeatExpense(
  row: components["schemas"]["Expense"],
  today: string,
) {
  return {
    day: today,
    amount: row.amount,
    category: row.category_code,
    account: row.account,
    counterparty: row.counterparty,
    note: row.note,
  };
}
