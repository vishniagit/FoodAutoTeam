> Sources: WB Team View — Google Sheet `1_H6gwfNhW6yDOivPqlU6i-L67rip_JFIcm4Eu7JPtEc`; OZON Team View — `1Z1OWOILyC3qAXWP9uvD7hPWmIwhFV3XE4FV72OLJWEM`. Both export publicly as xlsx: `https://docs.google.com/spreadsheets/d/<id>/export?format=xlsx`. Fixtures (export 18.11.2026): `tests/fixtures/teamview/wb.xlsx`, `ozon.xlsx`.

# Team View (WB / OZON): reconstructed calculation methodology

Reverse-engineered from the value-only exports `wb.xlsx` and `ozon.xlsx`, exported on 18.11.2026. The PROD files are closed, so every rule below was inferred from the data and then re-checked against every row.

**How to read the "Fit" figures.** A fit such as `76/76 (exact)` means the stated formula reproduces the sheet value on every row, to float precision. `79/79 (±0.005)` means it matches to the sheet's 2-decimal rounding. A **Bounds** entry gives the tightest interval the data allows for a threshold, so any cut inside that interval fits equally well. The value named in the formula is the most natural choice inside that interval; it is a choice, not a fact. Each rule carries one of three status labels:

* **CONFIRMED**: reproduced on all rows.
* **FITS (ambiguous)**: reproduced on all rows, but more than one rule fits.
* **NOT DERIVABLE**: the inputs are not in the export.

All verification scripts are in the same folder (`a*.py` for WB, `b*.py` for Ozon, with the shared loader in `common.py`). They read CSV copies of the sheets in `data/csv/`.

---

## 0. General conventions

| Topic | WB | Ozon |
|---|---|---|
| Row key | `nmID + barcode` (76 rows). Two nmIDs (1251361968, 1023807596) have 2 barcodes each. **ABCXYZ is per nmID** (74 rows). | `offer_id` (79 rows in Forecast/Replenishment/ABCXYZ). Change_Drivers has 61 rows, and 6 of those offer_ids are not in Forecast. |
| `snapshot_date` | 2026-11-17 (the data day; the export ran on 18.11) | No column. The OOS-date base is **2026-11-18** (`oos_date = 18.11 + floor(days)`). |
| Precision | Full float precision is stored. | Almost every numeric column is **stored rounded to 2 dp**, and later steps sometimes consume the rounded value (see raw velocity). Use `ROUND_HALF_UP` to 2 dp. |
| Windows | 7d, 14d, 30d, prev30d (= days 31–60 back), 90d | 7d, 14d, 30d, 90d, prev30d, plus a 90-day stock-history window |
| "Revenue" | `revenue_*` in ABCXYZ and Drivers is **actual sold revenue**. `revenue_30d_est` in Forecast is `sales_30d × price_now` (list price). | `revenue_30d`, `revenue_now` and the dashboard's `revenue_30d_est` are all **actual sold revenue**. |

The exact window alignment can only be checked against daily data: whether the 30d window ends on the snapshot day inclusive, and whether the snapshot day itself is counted. The window lengths are confirmed by `avg = sum / N`.

### Required input data (for a native re-implementation)

1. **Daily sales units per SKU** (WB per barcode, Ozon per offer_id), for at least 90 days. Prev30 (days 31–60) falls inside that.
2. **Daily actual revenue per SKU** (sale value), for at least 90 days. ABC uses 90d and Drivers uses 30d/prev30d. For the dashboard "Revenue trend angle 180 days", at least 180 days, plus prior days to compute the "vs previous" deltas.
3. **Daily stock history per SKU** for 90 days (Ozon: `days_in_stock`, `days_oos`, units sold on in-stock days). Also **stock 7 days ago** (Execution / Recovery block). WB currently uses no stock history.
4. **Current stock** per SKU.
5. **Current price** per SKU, plus a "last known price" fallback for SKUs with no sales in a window (WB Drivers).
6. **Competitor price** per SKU (Ozon only today).
7. **Promo-day identification**: a promo calendar or a spike-detection rule over daily units (Ozon now/prev 30d; WB spike units).
8. **Inbound supplies**: quantity and ETA per SKU (Ozon Replenishment; empty in this export).
9. Catalog: name, nmID/barcode/offer_id, vendor code. The name falls back to the vendor code when missing; WB has rows where `name` = "1201010229".
10. **The previous snapshot of the dashboard metrics**, needed for the Ozon ▲▼ arrows and the "п.п." deltas (see §3.6).

---

## 1. WB

### 1.1 AUTO_WB_Forecast (76 rows, sorted by `revenue_30d_est` desc)

| Column | Definition / formula | Inputs | Fit |
|---|---|---|---|
| sales_7d / 14d / 30d | Σ units over the trailing 7/14/30 days | daily units | (input) |
| sales_prev_30d | Σ units over days 31–60 back | daily units | equals Drivers.units_prev 76/76 |
| avg_day_7d / 14d / 30d | `sales_N / N` | — | 76/76 exact (each) |
| trend_ratio | `avg_day_7d / avg_day_30d`; 0 if avg30 = 0 | — | 76/76 exact |
| trend_status | `NO_SALES` if avg30 = 0; `SLOWING` if ratio < **0.75**; `ACCELERATING` if ratio > **1.25**; else `FLAT` | — | 76/76. **Bounds:** lower cut ∈ (0.7389, 0.7653]; upper cut ∈ [1.2245, 1.2782) |
| forecast_velocity | see below | — | the given hypothesis fits 65/76; the amended rule fits **76/76 exact** |
| stock_now | current stock | stock | (input) |
| days_to_oos | `stock_now / forecast_velocity`; 0 if stock = 0 and fv > 0; blank if fv = 0 | — | 76/76 exact |
| forecast_30d | `forecast_velocity × 30` | — | 76/76 exact |
| price_now | current price (list/seller price; source to confirm) | price | (input) |
| revenue_30d_est | `sales_30d × price_now`. **Not** actual revenue. | — | 76/76 exact |

**forecast_velocity (amended rule, 76/76):**
```
if sales_7d == 0:                         fv = avg_30d            # 8 SLOWING rows; the 0.5/0.5 blend would halve these
elif trend_status == SLOWING:             fv = 0.5·avg_7d + 0.5·avg_30d
elif trend_status == ACCELERATING:
    if sales_7d >= 3:                     fv = 0.7·avg_7d + 0.3·avg_30d
    else:                                 fv = avg_30d            # 3 rows with sales_7d ∈ {1,2}
else (FLAT / NO_SALES):                   fv = avg_30d
```
*FITS (ambiguous).* Thresholds of `sales_7d ≥ 3`, `≥ 4` or `≥ 5` all fit, and so does `sales_30d ≥ 6`. The data contains no ACCELERATING row with sales_7d ∈ {3,4}. A SLOWING row with sales_7d = 1 **is** blended, so the SLOWING branch only excludes sales_7d = 0.

### 1.2 AUTO_WB_Replenishment (76 rows)

| Column | Formula | Fit |
|---|---|---|
| sales_7d, sales_30d, stock_now, price_now, days_to_oos | same as Forecast | 76/76 |
| velocity_30d | **= Forecast.forecast_velocity** (not avg30) | 76/76 exact |
| target_stock_30d | `ceil(velocity_30d × 30 × 1.3)` | 76/76 exact |
| recommended_qty | `max(0, target_stock_30d − stock_now)` | 76/76 exact |
| risk_flag | decision table below | 76/76 |
| buy_decision | mapping below | 76/76 |
| abc_class / xyz_class / abcxyz_class | joined from ABCXYZ **by nmID**, so both barcodes of one nmID get the same class | 76/76 |
| snapshot_date | data date | — |

**risk_flag (evaluated top-down):**
```
v = velocity_30d, s = stock_now, d = s / v
v == 0 and s == 0   → NO_SALES_NO_STOCK
v == 0 and s > 0    → DEAD_STOCK
s == 0              → OOS
d < 5               → URGENT          bounds (4.918, 5.294]
d < 14              → SOON            bounds (13.33, 16.875]
d > 120             → HARD_OVERSTOCK  bounds [120, 128.82)   (d = 120.0 exactly is OVERSTOCK)
d > 60              → OVERSTOCK       bounds [60, 84.32)     (d = 60.0 exactly is OK)
else                → OK
```
Alternative that also fits 76/76: OVERSTOCK if `stock / target_stock_30d ≥ 2`, and HARD_OVERSTOCK if `≥ 3` (OK rows reach at most 1.0, OVERSTOCK rows are 2.0–2.23, HARD is 3.17). This is ambiguous; see the open questions.

**buy_decision:** OOS, URGENT → `URGENT_BUY`; SOON → `BUY_SOON`; OK → `NO_ACTION`; OVERSTOCK, HARD_OVERSTOCK, DEAD_STOCK → `STOP_BUY`; NO_SALES_NO_STOCK → `CHECK_MANUAL`. **76/76.**

**Row order:** grouped by risk in the order OOS, URGENT, SOON, OK, OVERSTOCK, HARD_OVERSTOCK, DEAD_STOCK, NO_SALES_NO_STOCK. Within each group, sorted by `revenue_30d_est` desc. Consistent on all 76 rows.

WB has **no buy_priority / priority_rank** columns. Those exist on Ozon only.

### 1.3 AUTO_WB_ABCXYZ (74 rows = one per nmID, sorted by revenue_90d desc)

| Column | Formula | Fit |
|---|---|---|
| revenue_30d / revenue_90d | Σ actual revenue over 30/90 days (summed across barcodes) | revenue_30d = Drivers.revenue_now |
| revenue_share_90d | `revenue_90d / Σ revenue_90d` | 74/74 (1e-12) |
| cumulative_share_90d | running Σ of share in revenue_90d-desc order | 74/74 (1e-9) |
| abc_class | `A` if cum ≤ **0.80**; `B` if cum ≤ **0.95**; else `C` | 74/74. **Bounds:** A/B ∈ [0.7935, 0.8125); B/C ∈ [0.9472, 0.9536) |
| sales_30d | Σ units over 30 days across barcodes | 74/74 |
| avg_daily_sales_90d | `units_90d / 90` | 74/74 |
| std_daily_sales_90d | **population** std (ddof = 0) over **all 90 calendar days, including zero days** | 74/74. Test: under population std, Σx² is an integer for 74/74 rows; under sample std, only for 14/74. |
| cv_sales_90d | `std / mean`; blank if mean = 0 | 74/74 exact |
| xyz_class | `NO_SALES` if **sales_30d = 0** (even when 90d sales > 0); else `X` if cv ≤ **0.5**; `Y` if cv ≤ **1.0**; else `Z` | 74/74. **Bounds:** X/Y ∈ [0.429, 0.511); Y/Z ∈ [0.9957, 1.0399) |
| abcxyz_class | string concatenation `abc + xyz`, which produces values like `CNO_SALES` | 74/74 |

### 1.4 AUTO_WB_Change_Drivers_Detail (76 rows, sorted by `delta` asc)

Windows: **now = last 30 days, prev = days 31–60** (units_now = Forecast.sales_30d, units_prev = Forecast.sales_prev_30d, 76/76).

| Column | Formula | Fit |
|---|---|---|
| revenue_now / revenue_prev | Σ actual revenue in each window | (input) |
| delta | `revenue_now − revenue_prev` | 76/76 |
| units_now / units_prev / units_delta | Σ units; `units_delta = now − prev` | 76/76 |
| price_now | `revenue_now / units_now`. If units_now = 0: a **fallback "last known price"** (18 of 21 such rows equal Forecast.price_now; 3 rows differ, so the source is unknown) | 55/55 rows with units > 0 exact |
| price_prev | `revenue_prev / units_prev`. If units_prev = 0: a fallback price (not derivable; 7 of 29 equal price_now) | 47/47 rows with units > 0 exact |
| price_delta_pct | `price_now / price_prev − 1` | 76/76 exact |
| price_effect | `(price_now − price_prev) × units_now` | 76/76 exact |
| volume_effect | `units_delta × price_prev` | 76/76 exact |
| (property) | `price_effect + volume_effect = delta` exactly | — |
| math_driver | `<Price label> / <Volume label>`, see below | 76/76 |
| business_driver | decision table below | 76/76 |
| days_oos | **mislabelled: it is `days_to_oos`** (stock / velocity, 0 when blank). WB has no stock history. | 76/76 exact |
| clean_velocity | `= Forecast.forecast_velocity` | 76/76 exact |
| marketing_spike | `YES` iff marketing_spike_effect > 0 | 76/76 |
| marketing_spike_effect | `spike_units × price_now`. spike_units is an integer on all 13 YES rows (1…29). **NOT DERIVABLE:** how spike units/days are detected needs daily units. | 13/13 integer |
| promo_effect, promo_revenue_est | 0 on all rows, so they cannot be verified | — |
| stock_now, risk_flag, buy_decision, trend_status | joined from Forecast / Replenishment | 76/76 |

**math_driver (WB):**
```
units_prev == 0 and units_now > 0  → "New SKU / Volume Up"
units_now == 0 and units_prev > 0  → "Lost Sales / Volume Down"
else Price label: "Price Up" if pct ≥ +3%, "Price Down" if pct ≤ −3%, else "Flat Price"
     Volume label: "Volume Up" if Δu > 0, "Volume Down" if Δu < 0, "Flat Volume" if Δu = 0
```
Price threshold **bounds:** up-cut ∈ (2.943%, 3.894%]; down-cut ∈ (−5.68%, −0.63%] (no rows fall between). **Ozon uses ±5% instead** (§2.4).

**business_driver (WB), first match wins, 76/76:**
```
1 units_now == 0 and units_prev == 0          → No Sales / No Signal
2 units_prev == 0                             → New SKU
3 stock_now == 0                              → OOS / Availability     (covers Lost Sales and the OOS + volume-up row)
4 units_delta == 0                            → Mixed / Review
5 units_delta < 0:
    risk_flag ∈ {URGENT, SOON, OOS}           → OOS / Availability     (i.e. days_to_oos < 14; no %-drop gate on WB)
    price_delta_pct ≥ +3%                     → Negative Price Response
    units_delta/units_prev ≤ −20%  [*]        → Demand Weakness / Non-price
    else                                      → Demand Drop
6 units_delta > 0:
    days_to_oos < 7                           → Availability / Low Stock    bounds (6.671, 7.045]
    price_delta_pct ≥ +3%                     → Strong Demand / Inelastic
    price_delta_pct ≤ −3%                     → Positive Price Response     (no WB row in this export)
    else                                      → Growth
```
[*] *FITS (ambiguous).* The data separates DWNP (drops of −50% to −99%) from Demand Drop (−5.9%, −15%). Any cut in (−50%, −15%] fits, and so does the alternative "trend_status = SLOWING → DWNP, else Demand Drop" (76/76). On Ozon the same two labels follow a **different** logic (price-based, §2.4).

### 1.5 AUTO_WB_Change_Drivers (summary sheet): STALE

According to EXPORT_LOG, this sheet was last exported on **2026-05-19** (3 exports in total). Its values do not match the current detail. **Do not use it.** The live summary is the Dashboard's "Driver Summary".

### 1.6 AUTO_WB_Dashboard

| Block / metric | Definition | Fit |
|---|---|---|
| Revenue 7d `817 136 ▲ +3,7%` | Σ actual revenue for 7d. The arrow is **vs the previous 7d** (equals "Revenue 7d vs prev 7d" = 0.0373). | NOT DERIVABLE: there is no 7d revenue in the sheets; `Σ sales_7d × price_now` = 835 115 ≠ 817 136 |
| Revenue 30d `3 725 583 ▼ −32,6%` | Σ revenue_now; vs Σ revenue_prev (5 530 054.76) | exact |
| Units 7d `620 ▲ +3,0%` | Σ sales_7d; vs prev 7d = Σ(sales_14d − sales_7d) | exact (0.02990) |
| Units 30d `2 907 ▼ −37,9%` | Σ units_now; vs Σ units_prev (4 678) | exact |
| Active SKU 30d `55 ▲ +17,0%` | count of **rows (barcodes)** with units_now > 0; vs rows with units_prev > 0 (47) | exact |
| New SKU 30d | **blank** (9 rows carry the "New SKU" driver) | — |
| Urgent SKU Count 15 | risk_flag ∈ {URGENT, OOS} (11 + 4) | exact |
| Soon / Overstock / No Sales-No Stock | SOON = 28; OVERSTOCK + HARD_OVERSTOCK = 5; NO_SALES_NO_STOCK = 13 | exact |
| STOP BUY 13 / CHECK MANUAL 13 / Total 76 | counts of buy_decision / rows | exact |
| Top 10 by Estimated Revenue 30d | first 10 Forecast rows by revenue_30d_est (= sales_30d × price_now) | 10/10 |
| Driver Summary | Σ units_delta and Σ delta by business_driver | 9/9 shown rows exact, but **OOS / Availability (−1 633 units, −1 786 011.13) is missing**, most likely a layout bug |
| Top Negative Contributors | **Not drivers.** Top 15 by revenue_30d_est among risk_flag ∈ {URGENT, SOON}. The "driver" column shows risk_flag, `units_delta` = −sales_30d and `revenue_delta` = −revenue_30d_est. Most likely a column-mapping bug: the Ozon version lists real drivers. | 15/15 |
| Urgent Replenishment | buy_decision = URGENT_BUY sorted by days_to_oos asc, top 10. The column labelled `avg_day_30d` actually holds **velocity_30d** (forecast velocity); `recom_qty_30d` = recommended_qty. | 10/10 |
| My Avg Price Now (SKU) 1 260.26 | simple mean of Forecast.price_now over **all 76 rows, including zeros** | exact |
| My Weighted Avg Price Now 1 353.46 | `Σ(price_now × sales_30d) / Σ sales_30d` (**units-weighted**; Ozon is revenue-weighted) | exact |
| Competitor * / Weighted Price Index * | blank: WB has no competitor data | — |
| Price Risk list | empty | — |
| No Sales / No Stock list | the 13 NO_SALES_NO_STOCK rows, labelled "NO STOCK / NO SALES" | 13/13 |
| OOS SKU current 4 | count of risk_flag = OOS (stock 0 **and** velocity > 0) | exact. Ozon counts differently (§2.6). |
| OOS 7d ago / restocked / recovered / recovery rate | blank on WB | — |
| Revenue trend angle 180 days, acceleration, Trend status | see §3.6 | NOT DERIVABLE |
| Sales Dynamics block | the ratios behind the arrows above | 4/5 exact (the Revenue 7d ratio needs 7d revenue) |

---

## 2. OZON

The Ozon sheets have a second header row with Russian descriptions, which are quoted below. Numbers are stored at 2 dp.

### 2.1 AUTO_OZON_Forecast (79 rows)

| Column (RU description) | Formula | Inputs | Fit |
|---|---|---|---|
| stock_now (Текущий остаток) | current stock | stock | — |
| sales_7d/14d/30d/90d | Σ units over the window | daily units | — |
| sales_on_stock_window | equals sales_90d in all rows (window = 90 days) | — | 79/79 |
| avg_day_7d/14d/30d | `sales_N / N` | — | 79/79 (±0.005) |
| avg_day_stock_window | `sales_on_stock_window / 90` | — | 79/79 |
| stock_history_days | 90 if the SKU has stock history, else 0 | stock history | — |
| days_in_stock (Сколько дней был в наличии) | count of days with stock > 0 in the 90d window | stock history | — |
| days_oos | `stock_history_days − days_in_stock` | — | 76/79. **3 anomalies:** 1201008141, 1201008142 and 1201010226 have history = 90 and in_stock = 0 but days_oos = 0. 1201010226 even has stock_now = 195. |
| in_stock_ratio | `days_in_stock / stock_history_days` (0 if no history) | — | 79/79 |
| sales_per_active_day ("active" = in-stock day) | `units sold on in-stock days / days_in_stock`. It is **not** `sales_90d / days_in_stock`: e.g. 1201010210 gives 1154/88 = 13.11, while 1181/88 = 13.42. | daily units + daily stock | consistent (spad × days_in_stock ≈ integer, 79/79), but the exact value is NOT DERIVABLE without daily data |
| lost_sales | `days_oos × sales_per_active_day` **if in_stock_ratio ≥ 0.5, else 0** | — | 79/79. **Bounds:** cut ∈ (0.43, 0.57] |
| adjusted_demand | `sales_on_stock_window + lost_sales` | — | 79/79 |
| adjusted_velocity | `adjusted_demand / 90` | — | 79/79 |
| stddev_units_active_days | std of daily units over in-stock days (population vs sample cannot be tested here) | daily data | NOT DERIVABLE |
| cv_active_days | `stddev / sales_per_active_day`; blank if no active day | — | 79/79 within rounding |
| confidence_score | `0.25·min(1, hist/90) + 0.25·in_stock_ratio + 0.25·1/(1+cv) + 0.25·min(1, sales_90d/30)`. The cv term is 0 if cv is blank; the score is 0 if history = 0. | — | **79/79 exact (2 dp)** |
| signal_quality | `HIGH` if conf ≥ 0.75; `MEDIUM` if conf ≥ 0.45; else `LOW` | — | 79/79. **Bounds:** HIGH cut ∈ (0.74, 0.75], MEDIUM cut ∈ (0.44, 0.45] |
| demand_class | `FAST` if sales_90d ≥ 100; `MEDIUM` if sales_90d ≥ 30; else `SLOW` | — | 79/79. **Bounds:** FAST ∈ (99, 100], MEDIUM ∈ (28, 30]. Neither fv nor adjusted_velocity separates the classes. |
| sales_share_30_in_90 | `sales_30d / sales_90d` | — | 79/79 |
| active_day_intensity | `sales_per_active_day / avg_day_stock_window` | — | 79/79 within rounding |
| trend_30_vs_stock_window | `avg_day_30d / avg_day_stock_window − 1` | — | 79/79 |
| raw_forecast_velocity | see below | — | **79/79 exact** |
| clean_forecast_velocity | see below | — | 79/79 |
| forecast_velocity | `= clean_forecast_velocity` | — | 79/79 |
| days_to_oos | `ROUND(stock_now / forecast_velocity, 2)`; 0 if stock = 0; blank if fv = 0 | — | 79/79 |
| oos_date | `2026-11-18 + floor(stock_now / forecast_velocity)` days (uses the unrounded quotient) | — | 79/79 |
| risk_flag | see §2.2 | — | 79/79 |
| marketing_spike_now / _prev | `YES` if promo_days ≥ 2 (alternative: promo_share ≥ some cut in (0.08, 0.32]) | promo days | *FITS (ambiguous)*: 7 rows have promo days; 1-day promos are flagged NO, 2/3/5-day promos YES |
| promo_days_30d_now / _prev | number of promo days in the window | **promo calendar or spike detection** | NOT DERIVABLE. On the flagged days units are only 1.56–6.5× the base velocity. |
| promo_velocity_30d_* | `promo-day units / promo_days` | daily units | (consistent) |
| promo_share_30d_* | `promo_days × promo_velocity / sales_30d` | — | 79/79 |
| base_velocity_30d_now / _prev | candidate: `(sales_30d − promo units) / (#days in the window with units > 0)` | daily units | consistent: the implied denominator is an integer on all 47 rows; NOT DERIVABLE exactly |
| promo_effect_prev_units | `promo_days_prev × promo_velocity_prev` (all units sold on promo days, **not** the excess over base) | — | 79/79 |
| promo_effect_prev_revenue_est | `promo_effect_prev_units × (revenue_now / units_now)` (current average sold price) | Drivers | 61/61 |
| qty_for_14d / 21d / 30d | `max(0, ceil(forecast_velocity × N − stock_now))`, with no safety factor | — | 79/79 exact (each) |

**raw_forecast_velocity (79/79):**
```
if confidence_score < 0.5 and sales_7d > 0:          # "low-rotation guard", 4 rows
    raw = avg_day_stock_window
else:
    raw = ROUND( 0.20·sales_7d/7 + 0.15·sales_14d/14 + 0.20·sales_30d/30
               + 0.15·sales_90d/90 + 0.30·ROUND(adjusted_velocity,2) , 2)   # half-up
```
The weights come from least squares (0.2001/0.1486/0.2004/0.153/0.2976) and fit exactly once rounded to 0.20/0.15/0.20/0.15/0.30. To match the last cent, `adjusted_velocity` must be used **rounded to 2 dp** while the other averages stay unrounded.
*FITS (ambiguous) for the guard:* any confidence cut in (0.45, 0.71] works, and `sales_30d > 0` can replace `sales_7d > 0`. The 4 guarded rows are exactly the 4 LOW ROTATION rows.

**clean_forecast_velocity (79/79):**
```
if marketing_spike_now == YES:  clean = base_velocity_30d_now          # 1 row (1201021138: raw 5.15 → 4.87)
else:                           clean = max(raw, ROUND(0.6·avg_day_30d, 2))   # floor binds only on the 4 guarded rows
```
The spike branch is supported by a single row. The 0.6 floor is supported by 4 rows, all of them low-rotation.

### 2.2 Ozon risk_flag (79/79)
```
fv = forecast_velocity, s = stock_now, c = confidence_score, d = s/fv
fv == 0 and s == 0          → NO STOCK / NO SALES
fv == 0 and s > 0           → SLOW / DEAD STOCK
s == 0:
    c ≥ 0.70                → REAL RISK              bounds (0.63, 0.71]
    c ≥ 0.40                → SOON                   bounds (0.34, 0.41]
    else                    → LOW CONFIDENCE RISK
c < 0.5 (low rotation)      → LOW ROTATION           conf bounds (0.45, 0.68]; seen only with d ≥ 140
d < 5                       → REAL RISK              bounds (3.85, 7.67]
d < 14                      → SOON                   bounds (11.99, 16.28]
d > 60                      → OVERSTOCK              bounds [52.11, 63.1)
else                        → OK
```
*FITS (ambiguous) for LOW ROTATION.* The rule as written fits. Equivalent alternatives: "d > 60 and c < t → LOW ROTATION, else OVERSTOCK"; `in_stock_ratio < 0.3`; `sales_90d < 10`. The REAL RISK/SOON day cuts can be anywhere inside their bounds; 5/14 is the obvious choice (WB uses 5/14 as well).

### 2.3 AUTO_OZON_Replenishment (79 rows, sorted by priority_rank asc)

| Column | Formula | Fit |
|---|---|---|
| abc, xyz, abc_xyz | from ABCXYZ | 79/79 |
| demand_class, signal_quality, confidence_score, stock_now, forecast_velocity, days_to_oos, risk_flag, qty_for_* | from Forecast | 79/79 |
| buy_decision | REAL RISK → `BUY NOW`; SOON → `PLAN BUY`; LOW ROTATION, LOW CONFIDENCE RISK → `CHECK MANUALLY`; OVERSTOCK, SLOW / DEAD STOCK → `STOP BUY`; OK, NO STOCK / NO SALES → `NO ACTION` | 79/79 |
| buy_priority | BUY NOW: abc ∈ {A,B} → HIGH, C → MEDIUM. PLAN BUY: A/B → MEDIUM, C → LOW. CHECK MANUALLY: LOW CONFIDENCE RISK → MEDIUM, LOW ROTATION → LOW. STOP BUY / NO ACTION → LOW. | 79/79 |
| priority_rank | `D + 100·abc# + 10·xyz# + min(9, floor(d/3)) + pen`, where D = 10000 (BUY NOW), 20000 (PLAN BUY), 30000 (CHECK MANUALLY), 90000 (STOP BUY), 99000 (NO ACTION); abc#: A=1, B=2, C=3; xyz#: X=1, Y=2, Z=3. The days bucket uses `d = days_to_oos`, and **d = 0 or blank counts as bucket 9**. pen = 0 if conf ≥ 0.70, 1 if conf ≥ 0.45, else 2. | **79/79 exact.** pen-cut bounds: (0.68, 0.71] and (0.44, 0.45]. Ties appear to be ordered by days asc, then confidence desc (not verified). |
| next_inbound_qty, next_eta_date, days_until_eta, demand_until_eta, gap_before_eta, survive_until_eta_flag, inbound_21d, inbound_30d | All rows: 0 / blank / `NO INBOUND`. Plausible semantics: demand_until_eta = fv × days_until_eta; gap = stock − demand_until_eta; survive flag YES/NO. | **NOT DERIVABLE** (no inbound data in this export) |
| recommended_qty_raw | `qty_for_14d` if demand_class = SLOW, else `qty_for_21d` (0 for STOP BUY, where it is 0 anyway) | 79/79 |
| recommended_qty_after_inbound | candidate `max(0, raw − inbound_21d)` | 79/79, but only trivially (all inbound = 0) |
| final_recommended_qty | `after_inbound` if buy_decision ∈ {BUY NOW, PLAN BUY, CHECK MANUALLY}, else **0** (NO ACTION rows have raw > 0 but final 0) | 79/79 |
| price_now | current price | input |
| competitor_price_now | competitor price (0 = none) | input |
| price_gap_pct | `price_now / competitor_price_now − 1`; 0 if no competitor | 79/79 |
| manager_comment | fixed text per risk_flag (8 texts) | 79/79 |

### 2.4 AUTO_OZON_Change_Drivers (61 rows, sorted by delta asc; "Last update 07:11")

The universe is every offer with units_now > 0 or units_prev > 0, or with revenue in either window. It includes 6 offers that are absent from Forecast; for those, days_oos/clean_velocity are 0 and the spike flags are blank. It excludes 4 Forecast SKUs that have 90d sales but none in the last 60 days.

| Column | Formula | Fit |
|---|---|---|
| revenue_now/prev, delta, units_now/prev/delta | as on WB (now = 30d, prev = 31–60d; units_now = Forecast.sales_30d) | 61/61 (55/55 for units_now; the 6 offers outside Forecast cannot be cross-checked) |
| price_now / price_prev | `revenue / units`; **0 when units = 0** (no fallback, unlike WB) | 61/61 |
| price_delta_pct | `price_now / price_prev − 1`; −1 when units_now = 0 | 61/61 |
| **price_effect** | `(price_now − price_prev) × units_prev`. **Differs from WB**, which multiplies by units_now. As a result price_effect + volume_effect ≠ delta on Ozon. | 61/61 (unrounded prices) |
| volume_effect | `units_delta × price_prev` | 61/61 |
| math_driver | Price label with **±5%** (up-cut bounds (4.98%, 5.24%]); `New Price` if price_prev = 0 and units_now > 0; `Flat Price` if both prices are 0. Volume label by the sign of units_delta. | 61/61 |
| business_driver | see below | **61/61** |
| days_oos | Forecast.days_oos (90-day OOS days, **not** days_to_oos as on WB) | 55/55 |
| clean_velocity, marketing_spike_now/prev, promo_effect_prev_* | from Forecast | 55/55 |

**business_driver (Ozon), 61/61:**
```
units_prev == 0 and units_now > 0                        → New SKU
units_delta == 0:  Flat Price → Mixed / Review ;  Price Up/Down → Low Price Sensitivity
units_delta > 0:   Flat → Growth ; Price Down → Positive Price Response ; Price Up → Strong Demand / Inelastic
units_delta < 0:
    days_oos > 0 and units_delta/units_prev ≤ −20%       → OOS / Availability   (drop bounds (−21.05%, −18.5%]; days ≥ 1)
    Flat Price   → Demand Drop
    Price Down   → Demand Weakness / Non-price
    Price Up     → Negative Price Response
```
Ozon has **no "Availability / Low Stock"** rule. A volume-up row with days_to_oos 0.54 is labelled Growth.

**Driver Summary block (columns X:AC of the sheet):** Σ units_delta and Σ delta per business_driver, sorted by revenue_delta asc. All values match. However, the "Top Negative Contributors" block is written over the last 2 summary rows. The "Top Negative Contributors" title sits on the **New SKU** row (84 / 98 102 are the New SKU sums), and **Positive Price Response (+259 units, +203 939) is lost entirely**. The dashboard copies only the first 8 rows. This is a layout bug.

**Top Negative Contributors:** the 15 rows with the most negative delta. 15/15.

### 2.5 AUTO_OZON_ABCXYZ (79 rows, sorted by revenue_90d desc)

| Column | Formula | Fit |
|---|---|---|
| revenue_90d / revenue_30d | Σ actual revenue (revenue_30d = Drivers.revenue_now) | 55/55 cross-check |
| revenue_share / cum_share / abc | as on WB: A ≤ 0.80, B ≤ 0.95 | 79/79. **Bounds:** A/B ∈ [0.7907, 0.8097); B/C ∈ [0.9459, 0.9514) |
| cv_active (Волатильность — только активные дни) | **Computed differently from Forecast.cv_active_days** (equal on only 47/79 rows). It is blank for 29 rows, including several with 90d sales. | NOT DERIVABLE without daily data |
| xyz | `Z` if cv blank; `X` if cv ≤ 0.5; `Y` if cv ≤ 1.0; else `Z` | 79/79. **Bounds:** X/Y ∈ [0.41, 0.55); Y/Z ∈ [1.00, 1.02) |
| days_in_stock, days_oos, in_stock_ratio, confidence_score, signal_quality, demand_class | = Forecast | 79/79 |
| sales_per_active_day | `sales_90d / days_in_stock`. **Differs from Forecast**, which counts only sales on in-stock days. | 78/79 (1 row off by 0.01 through rounding) |
| action | `GROW` if abc ∈ {A,B}; C: `WATCH` if demand_class ∈ {FAST, MEDIUM}, `CLEANUP` if SLOW | 79/79. Untested: what an A/B SKU with SLOW demand would get (no such row exists). |

### 2.6 AUTO_OZON_Dashboard

| Metric | Definition | Fit |
|---|---|---|
| Revenue 30d 5 291 110 | Σ Change_Drivers.revenue_now (**61-offer universe**; Scenarios uses 5 203 823 = ABCXYZ universe) | exact |
| Units 30d 4 082 | Σ Change_Drivers.units_now | exact |
| Units 7d 761 | Σ Forecast.sales_7d | exact |
| Revenue 7d 1 000 602 | 7d actual revenue | NOT DERIVABLE (Σ s7 × price = 1 005 267) |
| ▲▼ % next to the MAIN figures | **not** vs the previous period (Revenue 30d shows ▼ −0.5% while Sales Dynamics shows −34%). Most likely the change vs the **previous snapshot** (yesterday's value). | NOT DERIVABLE (needs yesterday's export). **The WB arrows mean vs previous period.** |
| Active SKU 30d 50 | Drivers rows with units_now > 0 (Forecast-only would give 46) | exact |
| New SKU 30d 5 | New SKU drivers present in Forecast (6 in Drivers; 1201010233 is not in Forecast) | exact under that reading |
| Urgent 15 / Soon 12 / Overstock 7 / No Sales-No Stock 19 | counts of REAL RISK / SOON / OVERSTOCK / NO STOCK / NO SALES | exact |
| STOP BUY 8 / CHECK MANUAL 5 / Total 79 | counts | exact |
| Top 10 by Estimated Revenue 30d | by ABCXYZ.revenue_30d desc; `revenue_30d_est` = **actual** revenue_30d | 10/10 |
| Driver Summary | first 8 rows of the Drivers summary (see the bug in §2.4) | 8/8 |
| Top Negative Contributors | = Drivers top 15 | 15/15 |
| Urgent Replenishment | buy_decision ∈ {BUY NOW, PLAN BUY} **and stock > 0**, sorted by days_to_oos asc, top 10. The column labelled `avg_day_7d` actually holds **forecast_velocity**; `recom_qty_21d` = final_recommended_qty. | 10/10 |
| My Avg Price Now (SKU) 1 391,19 | mean of price_now over rows with price > 0 | exact |
| My Weighted Avg Price Now 1 378,55 | `Σ(price_now × revenue_30d) / Σ revenue_30d` over all rows (**revenue-weighted**) | exact |
| Competitor Avg Price (SKU) 962,71 | mean of competitor_price_now > 0 (35 SKUs) | exact |
| Competitor Weighted Avg Price 1 034,32 | revenue_30d-weighted mean over SKUs with a competitor | exact |
| Weighted Price Index 0,98 / Gap −0,02 | **NOT DERIVABLE.** No combination of sheet prices gives 0.98: my/competitor ratios are 1.35–1.39 and all gaps are positive. Probably a different source, e.g. Ozon's own price index. | 0 candidates fit |
| No Sales / No Stock list | NO STOCK / NO SALES rows. The `days_oos` shown is 90 − days_in_stock (shows 90 where Forecast has 0). | top 15 of 19 shown |
| Price Risk (>10% above competitor) | price_gap_pct > 0.10 sorted desc, top 15 (34 qualify) | 15/15 |
| OOS SKU current 34 | count of stock_now = 0 over **all** rows, including never-stocked ones. WB counts only risk = OOS. | exact |
| OOS SKU 7d ago 37; Restocked last 7d 4; Recovered 3; Still suppressed 1; Recovery rate 0.75 | Candidate definitions: OOS 7d ago = stock 0 on day −7; restocked = OOS 7d ago and stock > 0 now; recovered = restocked with sales in the last 7d; suppressed = restocked − recovered; rate = recovered/restocked. | partly checkable only: `OOS trend % = 34/37 − 1 = −0.0811` exact and `0.75 = 3/4` exact; the rest NOT DERIVABLE (needs stock 7d ago) |
| Sales Dynamics: Revenue 30d vs prev −0.34, Units 30d vs prev −0.34, Active SKU vs prev −0.07 | Drivers universe | exact (−0.3405 / −0.3383 / 50/54 − 1) |
| Units 7d vs prev 7d −0.07 | Forecast universe gives −0.058 (would display −0.06) | does not match; probably includes the 6 offers outside Forecast |
| Revenue trend block | see §3.6 | NOT DERIVABLE |

### 2.7 AUTO_OZON_Scenarios (all figures reproduced)

| Metric | Formula | Fit |
|---|---|---|
| Current Revenue 30d 5 203 823 | Σ ABCXYZ.revenue_30d (79-SKU universe) | exact |
| Observed OOS Impact 2 725 552 | −Σ delta of rows with business_driver = OOS / Availability | exact |
| Modeled OOS Recovery 3 471 110,52 | Σ lost_revenue over **every SKU with days_oos > 0 and clean_velocity > 0** (45 SKUs, no ABC or signal filter) | exact |
| ↳ lost_units | `ROUND(days_oos × clean_velocity, 2)`. Note: days_oos counts OOS days over **90 days**, yet the result is presented as recoverable "30d" revenue. | Σ 2 649,26 exact; top-10 10/10 |
| ↳ lost_revenue | `lost_units × price_now` | exact |
| No OOS Revenue 30d | current + modeled recovery | exact |
| Observed Price Impact 56 077 | −Σ delta of Negative Price Response rows | exact |
| Modeled Extra Units 474,17 | Σ over SKUs with **price_gap_pct > 0.10** and units_30d > 0 (32 SKUs) of `ROUND(units_30d × price_gap_pct(rounded 2 dp) × 0.5, 2)`. The uplift coefficient is **0.5 × gap**. | exact. Gap-cut bounds: [0.01, 0.11), since the 0.05 and 0.10 cuts give the same set |
| Modeled Price Upside 457 048,405 | Σ `extra_units × competitor_price_now`. It ignores the revenue lost by cutting the price on existing units. | exact |
| Healthy Core Revenue 4 847 054 / SKU count 30 / share 0,9314 / avg 161 568,47 | ABC ∈ {A, B} **excluding risk_flag = OVERSTOCK** (excludes 1206010207 AY and 1201003132 BZ). Equivalent here: buy_decision ≠ STOP BUY. | exact |
| Overstock Capital at Risk 921 662 | `Σ stock_now × price_now` over risk_flag = OVERSTOCK (retail price, **not cost**; excludes SLOW / DEAD STOCK, which would add 292 305) | exact |
| Capital at Risk / Revenue 30d 0,1771 | 921 662 / 5 203 823 | exact |
| Total Potential Revenue 30d 9 131 981,925 | current + OOS recovery + price upside | exact |
| Total Potential Upside % 0,7549 | total / current − 1 | exact |

There is no Scenarios sheet for WB.

---

## 3. Cross-cutting notes and inconsistencies (to decide when re-implementing)

1. **Forecast velocity differs completely.** WB uses a 7d/30d blend chosen by trend status. Ozon uses a fixed 5-term blend with OOS-adjusted demand, a low-rotation guard, a promo clean-up and a floor.
2. **Risk days thresholds** look the same on both (5 / 14 / 60 days), but Ozon adds confidence gates and the extra classes LOW ROTATION and LOW CONFIDENCE RISK. WB has HARD_OVERSTOCK (> 120 d).
3. **Order quantity.** WB: `ceil(v·30·1.3) − stock` (30 days + 30% buffer). Ozon: `ceil(v·21 − stock)`, or 14 days for SLOW demand, with no buffer.
4. **Driver logic differs.** The price-flat band is ±3% on WB and ±5% on Ozon. price_effect is multiplied by units_now on WB and by units_prev on Ozon. The OOS test uses risk_flag on WB and 90d OOS days plus a ≥ 20% drop on Ozon. "Demand Drop" vs "Demand Weakness / Non-price" is volume-magnitude- or trend-based on WB and price-based on Ozon. Only WB has "Availability / Low Stock".
5. **"revenue_30d_est"** means list-price × units on WB but actual revenue on Ozon.
6. **The weighted price** is units-weighted on WB and revenue-weighted on Ozon.
7. **"OOS SKU current"** counts stock 0 with sales on WB (4) but every stock-0 row on Ozon (34).
8. **The ▲▼ arrows** compare with the previous period on WB and with (apparently) the previous snapshot on Ozon.
9. **The ABC cv on Ozon** uses a different "active days" definition from the Forecast cv.
10. **Universe mismatch on Ozon:** the dashboard revenue uses 61 driver offers, while Scenarios and ABC use 79 forecast offers.

### 3.6 Revenue trend angle / acceleration (both dashboards): NOT DERIVABLE

| Metric | WB | Ozon |
|---|---|---|
| Revenue trend angle 180 days | −1,778% ▼ −0,020 п.п. | 0,709% ▼ −0,118 п.п. |
| Revenue acceleration | −0,038% ▼ −0,133 п.п. | −0,612% ▲ +0,041 п.п. |
| Trend status | Flat / noisy | Flat / noisy |
| Normalized trend angle / acceleration / status | blank / blank / Flat / noisy | 0,599% ▼ −0,149 / −0,455% ▲ +0,117 / Flat / noisy |

Daily revenue is not in the export, so these cannot be verified. The format suggests the following **candidate** (to confirm):

* angle = OLS slope of daily revenue over the last 180 days ÷ mean daily revenue, expressed as % per day.
* acceleration = the same slope on a recent sub-window minus the slope on the earlier sub-window (or the quadratic term).
* "п.п." = the change vs the previous snapshot's value.
* status = "Flat / noisy" when |angle| is below a threshold or the fit R² is low.
* "Normalized" = the same calculation on OOS-adjusted or smoothed revenue.

The window lengths, the normalisation and the status thresholds all need the owner's formula, or at least 2 consecutive snapshots plus daily revenue, to back-fit.

---

## 4. Open questions for the owner

**Data definitions**
1. **Which price field is "revenue"** (WB `priceWithDisc` / `finishedPrice` / `forPay`; Ozon `price` / `payout`)? And which field is `price_now` (list price, or price after the seller discount)?
2. **Window alignment:** does "last 30 days" end on the snapshot day inclusive? Is the snapshot day the previous calendar day (WB `snapshot_date` = 17.11 vs Ozon base 18.11)?
3. **WB Drivers price fallback:** when a SKU has no sales in a window, which "last known price" is used for price_now/price_prev? 3 of 21 rows do not equal the current price.
4. **Ozon "active day":** the Forecast `sales_per_active_day` counts only sales on days with stock > 0, while ABCXYZ uses `sales_90d / days_in_stock` and a different cv. Which definition is intended? Is stock measured at the start or the end of the day?
5. **Ozon stock-history anomalies:** 1201008141, 1201008142 and 1201010226 have history = 90 but in_stock = 0 and days_oos = 0, and 1201010226 has stock 195 now. Is this a known data gap?

**Thresholds the data cannot pin down (any value in the bracket fits today)**
6. WB forecast velocity: should ACCELERATING with very low weekly sales fall back to avg30? The cut is `sales_7d ≥ 3/4/5`, or `sales_30d ≥ 6`. Is "sales_7d = 0 → avg30" intentional for SLOWING?
7. WB trend cuts: exactly 0.75 / 1.25? (bounds (0.739, 0.765] and [1.224, 1.278)).
8. WB risk: URGENT < 5 d, SOON < 14 d (bound up to 16.9), OVERSTOCK > 60 d, HARD_OVERSTOCK > 120 d? Or is overstock defined as stock ≥ 2× / 3× target_stock_30d? Both fit today.
9. WB business driver: is "Demand Weakness / Non-price" vs "Demand Drop" decided by the size of the volume drop (cut between −15% and −50%) or by trend_status = SLOWING? Is the "Availability / Low Stock" cut exactly 7 days? Should WB adopt the Ozon logic instead?
10. Price-flat band: ±3% on WB and ±5% on Ozon. Intentional?
11. price_effect uses units_now on WB and units_prev on Ozon. Which is intended? Only the WB variant decomposes delta exactly.
12. Ozon OOS driver: is it "days_oos > 0 **and** units drop ≥ 20%" (the cut lies between −18.5% and −21.05%)? Is days_oos meant to be the 90-day OOS count or OOS days inside the current 30d window?
13. Ozon risk confidence gates: stock 0 with conf ≥ 0.70 → REAL RISK (bounds 0.63–0.71); conf < 0.40 → LOW CONFIDENCE RISK (0.34–0.41); LOW ROTATION when conf < 0.5 (0.45–0.68)? Or is LOW ROTATION based on in_stock_ratio or sales volume?
14. Ozon raw velocity: weights 0.20/0.15/0.20/0.15/0.30 on avg7/avg14/avg30/avg90/adjusted_velocity? Is the low-rotation guard (raw = 90d average) and the clean floor of 0.6 × avg30 intentional?
15. Ozon lost-sales gate: in_stock_ratio ≥ 0.5? (bounds 0.43–0.57).
16. Ozon demand_class: sales_90d ≥ 100 → FAST, ≥ 30 → MEDIUM?
17. Ozon priority_rank tail: is the days bucket `min(9, floor(days/3))` with days = 0 treated as 9 (stock-0 SKUs get the *lowest* urgency inside their group)? Is the confidence penalty cut 0.70 / 0.45?

**Promo / spike logic (needs daily data or a calendar)**
18. How are promo/spike days detected (promo calendar, or units > k × baseline; what k and baseline)? Flagged days show as little as 1.56× base. Is the spike flag "≥ 2 promo days" or "promo share ≥ X%"?
19. WB marketing_spike_effect = spike units × price. How are spike units counted (excess over baseline, or all units on spike days)? On Ozon, promo_effect_prev_units counts **all** units on promo days, not the excess.
20. Ozon base velocity: is the denominator the days with sales > 0 in the window (as the data suggests)?

**Replenishment / inbound**
21. Inbound logic (all empty today): what is the data source for supplies + ETA? Is `after_inbound = max(0, raw − inbound_21d)`? How are demand_until_eta, gap_before_eta and the survive flag defined?
22. NO ACTION rows keep raw > 0 but final = 0. Intended? And should CHECK MANUALLY carry a quantity?

**Dashboard / scenarios**
23. Ozon ▲▼ next to the MAIN figures and Pricing: are they vs the previous day's snapshot? WB arrows are vs the previous period.
24. Weighted Price Index 0.98 / gap −2%: what is the formula and the competitor source? It cannot be reproduced from the sheet prices, which give ratio ≈ 1.37.
25. Revenue trend angle / acceleration / normalized / status: what is the exact formula (window, regression, normalisation, status thresholds)?
26. Execution / Recovery: please confirm the definitions of "restocked", "recovered" and "still suppressed", and the 7-day lookback.
27. Scenarios: Modeled OOS Recovery multiplies **90-day** OOS days by velocity yet is labelled 30d revenue. Intended? Should Price Upside net out the price cut on existing units? Should Capital at Risk use cost instead of retail price, and include SLOW / DEAD STOCK? Is the elasticity of 0.5 (extra units = 0.5 × gap × units) a deliberate assumption? Is "Healthy Core" = A/B minus OVERSTOCK?
28. Known layout bugs. Should they be fixed in the native version?
    - WB Dashboard Driver Summary omits OOS / Availability.
    - WB "Top Negative Contributors" shows risk flags and −sales instead of drivers.
    - The Ozon Drivers summary loses Positive Price Response, and New SKU is relabelled.
    - AUTO_WB_Change_Drivers is stale since 19.05.
    - Mislabelled columns: WB `days_oos` is days_to_oos; the Urgent-Replenishment `avg_day_*` columns hold forecast velocity.
29. Universes: Ozon dashboard revenue uses 61 driver offers (5.29 M) while Scenarios uses 79 forecast SKUs (5.20 M). WB Active SKU counts barcodes while ABC counts nmIDs. Which universe should the platform use?
