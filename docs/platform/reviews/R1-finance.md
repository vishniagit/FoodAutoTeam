## Review 1: finance logic and money correctness (commit b2bbc25, stand copy, read-only)

The control figures check out. October net revenue is 9 505 855,01 and pre-tax profit is 1 143 283,67. I recomputed every subtotal from its rows and it matches to the kopeck. WB/Ozon fees reconcile to the P&L (`difference 0.00`). Expense requests are not double-counted: in November, 5×12,34 = 61,70, and the paid allocations are subtracted correctly. The lot allocation maths is exact (largest remainder). Nothing below repeats P25.

### 1. Findings

| # | Sev | Where | What is wrong | Evidence | Fix |
|---|---|---|---|---|---|
| 1 | critical | `services/cash_ledger.py:68 validate`, `:96 write`, `:291 apply_import`; `finance_input.py:81 delete`, `:102 bulk-category` | Closing a month does not lock the journal. Manual create, edit, delete, bulk category and import still change entries of a closed month. The P&L and structure stay frozen, so the journal silently disagrees with them. | No `PnlMonth`/`closed` check anywhere in `cash_ledger.py`. By contrast, `cash_rules.py:74`, `finance_sources_review.py:115` and expense request confirm do skip or block closed months. | Add one `assert_month_open(period)` to `validate()`, delete and `apply_import` (409, "открыть корректировку"). |
| 2 | major | `platform_v3/finance.py:51-56`, `Closing.tsx` | You can close a month in the platform but cannot reopen it. The error text says "откройте корректировку", but no reopen route or button exists. | Only the old `domains/pnl.py:170` has `'reopen'`; `grep reopen` in `platform/src` finds nothing. | Mount `POST /v3/pnl/{month}/reopen` with head-only access and a required reason; add a button on the closing tab. |
| 3 | major | Выплаты площадок; `payout_register_v2.listing` | The payout register ignores bank receipts that are already in the journal. | All 17 periods show «Ожидается» with 14 673 548,14 ₽ open. The journal holds 42 `marketplace_income` rows worth 22,2 M ₽ since 16.08. `expected_payouts` and `bank_receipts` both have 0 rows. | Suggest matches from `opex_entries` by account and date window; save them as receipts after one-click confirmation. |
| 4 | major | `PayoutReconciliation.tsx:124`; `payout_register_v2.py:96` | The receipt form defaults to «Сверить / принять разницу» and accepts any shortfall with no limit. The difference is not shown before submit. | `tolerance = short`, no cap. A first partial Ozon receipt (Ozon pays about weekly, the register is half-monthly) marks the whole period reconciled. | Default to "mismatch"; show the difference; above a threshold, require head approval. |
| 5 | major | `payouts_v2.py:40` (`days=90`) | The register only looks back 90 days. Older unreconciled periods drop out of «Ожидается»; the oldest one is truncated. | Ozon 16–31.08 shows 2 274 583,56 counted from 17.08 only (`complete False`). | Keep every period that is not reconciled; never trim inside a period. |
| 6 | major | `business_accrual.py:25`; `cash_ledger.accrual_rows` (direction `out` only) | Wholesale («Оптовая выручка») and other income can never reach the P&L. The other_income code path is dead. | October has 76 673,42 `other_income/wholesale` in the journal; P&L «Прочие доходы» is None. | Map inflow categories with a `pnl_code` into revenue or other_income (wholesale COGS needs the same). |
| 7 | major | `cash_ledger.py` validate (`in` + opex is rejected, `amount>0`) | Expense refunds or credit notes cannot reduce the expense. They end up booked as income. | Data example: «озон возврат платежа за товар блогерам» 1 415 is booked as `marketplace_income`. | Allow `direction='in'` on expense kinds as a negative accrual. |
| 8 | major | `pnl_sources.py:119-131` | While the ads source is "unresolved", the draft silently leaves out journal ads. Preliminary profit is overstated by 134 532,43. | October journal `ads` = 134 532,43; P&L advertising = marketplace fees only, 153 551,33. | Show both sources in the draft (flagged), or show the excluded amount on the waterfall. |
| 9 | major | `platform_finance_input.py:75-78` (Платёжный календарь) | The ДДС shows outflows only. Transfers between own accounts count as spending, and there are no inflows and no balance. | October `transfer` actual 2 583 000 appears as an outflow; the matching inflow is missing. | Exclude transfers (or net them); add inflows plus opening and closing balance per account. |
| 10 | major | `platform_finance_advanced.py:13`; `platform_finance_input.py:223` | Both XLSX money formats are broken. | Rendered in LibreOffice: P21 `'# ##0,00'` turns 1 367 416,32 into «1,3 67,416 ₽» and 12,34 into «012 ₽», losing kopecks. P14 `'# ##0.00'` gives «1367 416.32 ₽». | Use `#,##0.00 "₽"` in both. |
| 11 | major | `/v3/finance/export kind=expenses` | The «Журнал расходов» export mixes income, transfers and loan inflows as positive «Сумма». There is no direction or kind column, so summing the column is meaningless. | October file has 78 rows, including 4,15 M marketplace income and 2,58 M transfers in plus 2,58 M out. | Add «Направление» and «Назначение» columns (or a signed amount), and filter `direction` by default. |
| 12 | minor | `lot_costs.py:32,46` | Lot unit cost is total ÷ received units including defective, which understates the cost of sellable units. No write-off is posted, and lot costs never feed cost versions or COGS. | `basis: received_units_including_defective`; `lot_costs` has 0 rows (feature unused). | Divide by good units, or post defects to writeoffs; add "apply as cost version". |
| 13 | minor | P&L blocker vs журнал | A head without a payroll grant sees «Неразнесённых: 13» but cannot open 3 of them. | 3 unclassified rows worth 354 200 ₽ are hidden by `visible_query`. | Show "N hidden, needs ФОТ access" with a hand-off. |
| 14 | minor | `/v3/finance/unit` | Unit-economics YM revenue is 1 550,00 below the P&L, with no unlinked bucket. `actual.profit` comes back unrounded. | YM 355 893,01 vs P&L 357 443,01; profit returned as `'25502.710000'`. | Add an "unlinked offers" line; quantize to kopecks. |
| 15 | minor | `model.ts:47 lastMonth()` | The default month uses UTC. From 00:00 to 03:00 MSK on the 1st it opens two months back. | `setUTCMonth`. | Compute the month in Europe/Moscow. |

Also minor:
- `payouts_v2` sums money as `float8`. It is correct after rounding today (982 238,37), but it should be `numeric`.
- Budget plan-fact has no totals, and its variance colour ignores sign (overspend vs extra revenue).
- The P&L export has no sign column (expenses are positive).

### 2. Missing but needed
- **Automatic matching of bank receipts to payouts.** Without it the payout register is double data entry, and its «Ожидается» figure is wrong.
- **Real ДДС.** Inflows, opening and closing balances per account, and a cash-gap forecast; today's calendar is an outflow list.
- **Period lock with audited reopen** across journal, imports, cost versions and requests.
- **Refunds and credit notes** posted against the expense article.
- **B2B or wholesale revenue and its COGS** in the P&L.
- **Tax accrual helper.** The rate and regime are already in settings, so the system could suggest УСН/НДС amounts instead of always needing manual input.
- **Supplier payables aging.** Notes like «долг по отсрочке» show debts that are tracked only in free text.
- **Plan-fact totals** (net revenue, EBITDA, profit) and quarter/YTD views; the API allows 12 months, the UI only 3.
- **Draft-sensitivity panel** saying "what is excluded from this draft and how much": unresolved ads, 13 unresolved payments, 2 423 031 ₽ of pending import rows.

Nothing in the repo or services was modified. The temporary scripts and cookie jars I created on the server are deleted.
