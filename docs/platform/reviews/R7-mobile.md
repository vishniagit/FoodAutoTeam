## Reviewer 7: mobile (390/430/768) and accessibility

**Stand:** 13110, INT `b2bbc25`, logged in as stand-head. I changed no files on the server or in the repo.

**Evidence:**
- On the server: `/tmp/claude-review-7/out/` (PNGs and probe JSON) and the scripts in `/tmp/claude-review-7/*.cjs`.
- Local copies: `/tmp/claude-1000/-home-vishnia/ffba1ca8-aa76-4533-a71c-873e3681a296/scratchpad/review7/shots/`

**What is already good:**
- No page scrolls sideways in any of the 15 sections at 390, 430 or 768.
- axe (WCAG 2.2 A/AA) found 0 violations on all 15 sections at 390 light/dark, 430 light and 768 light/dark. It also found 0 in 10 opened states, light and dark: menu, search, notifications, assistant, inspector, bulk bar, chart settings, new task, feedback item.
- The Radix focus trap held: 0 escapes in 40 Tabs, and Esc closes every overlay.
- Every control shows a 2px focus outline.
- Reduced motion is handled globally.
- Input fields are 16px (no iOS zoom), page zoom is allowed, and the smallest text is 13px.

**Method warning:** `COLOR_SCHEME=dark` in ui-check `common.cjs` does not switch the theme for a user whose saved theme is "light" (stand-head's is). Earlier "dark" ui-check runs may have been light. I forced dark by rewriting the `/api/v3/me` response in the browser only.

| # | Sev | Screen / width | Issue | Evidence | Fix |
|---|---|---|---|---|---|
| 1 | High | Sales, Reports, AI tables, Team, Autopilot, Sales/reviews at 390/430; Sales also at 768 | Tab labels squeeze to 44px and print over each other ("ГеографВоронкаЦены") | `.tab` width 44 vs content 55–115px; tab strip 607 vs 358px | Cause: the mobile.css rule `button{min-width:44px}` removes the browser's default protection against shrinking. Add `.tabs>.tab{flex-shrink:0}`, or apply the 44px minimum width to icon buttons only |
| 2 | Med | Same cause, 390 | Other buttons get clipped too: "Все площадки" 108/140px, "Прошлый период" 123/162, "Октяб…"; "Закрыть месяц" text runs past its border (98/105); 7 clipped buttons on Tasks, 6 on Feedback | q3 probe | Same fix as #1 |
| 3 | High | Finance → "Итоги и полнота расчёта", 390 | The frozen first column is 356px, the full container width. The 3 value columns slide under it, so the values are never visible | cells `356S,147,140,146`; `fin2.png` | Cap the frozen column at about 45%, or show cards below 480px |
| 4 | Med | Products, Finance at 390 | Tables scroll inside a second vertical scroller: Products table area 600px tall holding 4993px of rows; the P&L table has 4px of inner scroll that cuts off the last row. Sticky headers stick to the inner box, so on page scroll the header leaves | `products scroll: h=600 sh=4993`; `fin-strip.png` | Scroll only one direction on phone (remove the inner vertical scroll at ≤768) or use P26 cards |
| 5 | Med | Bulk bar (Products/Feedback), 390 | The bar is 358×142, fixed 12px from the bottom, with no iPhone safe-area offset. The page has only 24px bottom padding, so the bar covers the last rows and focused rows (WCAG 2.4.11) | `i1.png` | Add `env(safe-area-inset-bottom)`, reserve bottom padding while the bar shows, make it one compact row |
| 6 | Med | Tasks, Products, Feedback, Supply at 390 | The first data starts at 711 / 740 / 683 / 814px (screen is 844). Above it: stacked filters plus desktop-only actions ("Горячие клавиши раздела", "Сохранить вид", "Колонки") | `m1.png`, q3 `firstdata` | One "Фильтры (n)" sheet on phone; hide shortcut and view buttons on touch devices |
| 7 | Med | Search (Ctrl K); inspector | Closing search sends focus to `<main>`, not the search button (3 of 3 runs). Closing the inspector with Esc sends focus to `BODY` | q4 | The shared `Dialog` records the opener only on focusin after it mounts. Record the opener when the dialog opens, as `SidePanel` does; return focus to the row |
| 8 | Med | Tasks; Products rows | Invisible keyboard stops: the active, empty tab panel has tabindex=0 and is 238×0. Product rows take focus (tabindex=0, labelled) but Enter does nothing; only a click opens them | TABSEQ, q4 | `tabIndex=-1` on empty panels; Enter on a row opens the inspector |
| 9 | Med | Charts on Home, Sales, Finance; Supply | Touch targets below 44px: "Выгрузка данных" 125×32 on every chart; WB/Ozon/ЯМ legend toggles 32px; chart-settings checkboxes 32px; "Обновить остатки" link 129×17 (below 24px, fails WCAG 2.5.8) | probe `small44s/small24s` | Bring all of these up to 44px tall |
| 10 | Low-Med | Charts at 390 | About 250px of controls sit above a roughly 170px chart (description, view select, settings, expand, export, constructor link). Waterfall label "До налогов" wraps into its neighbour. On Sales KPI cards the info icon sits alone on its own line | `home-strip.png`, `sales-strip.png` | Put the chart actions in one "⋯" menu on phone; chart at least 220px tall |
| 11 | Low | Editor, Factory at 390 | The "Перетащите товар из реестра" drop zone (and "Упаковка") appear above the Editor heading; dragging does not work on touch | `m3.png` | Hide on touch devices (`pointer:coarse`); move below the heading |
| 12 | Low-Med | Installed app (PWA) | Notification cards are placed from a fixed top offset and ignore the notch inset while the top bar grows by it, so they overlap the top bar. Toasts have no safe-area offset. One fixed `theme-color` with status bar "default", so the status bar mismatches the dark theme | `mobile.css` `.notice-cards`; `index.html` | Add `env()` offsets; a second `theme-color` for dark |
| 13 | Low | 768 portrait / 844×390 landscape | Phone layout is chosen by width only (`max-width:768px` includes 768). iPad portrait gets the phone layout. A phone in landscape gets the desktop layout: 240px sidebar whose menu area is 146px tall (4 of 15 sections visible); 65 controls under 32px on Products | `land.png`, q6 | Phone layout for `(max-width:767px), (max-height:500px) and (pointer:coarse)` |
| 14 | Low | Top bar | The menu button has no `aria-expanded`/`aria-controls` (the bell and AI buttons do). Search button's name comes only from `title` (its text is hidden). Items in the mobile menu are centred, which is harder to scan | kb probe | Add the attributes; left-align the items |
| 15 | Low | Products → "Доли площадок" | Platform shares are shown as coloured segments only. Screen readers get an `aria-label` and there is a tap popover, but sighted users cannot read the shares at a glance (WCAG 1.4.1) | q3 | Show the leading share % as text, or use patterns |

Not repeated here: the AI-table toolbar crowding and P25 A06/A07 (finance/supply tab rows). The supply tab rows still wrap into 7 rows at 390.

### Systemic fixes
1. **44px rule (#1, #2, #9):** change the global 44px minimum width to target icon-only buttons only. Set `flex-shrink:0` on tabs, chips and filter buttons. Add a check to `ui-check` that flags any button whose content is wider than the button (`scrollWidth > clientWidth`). The current checks did not catch #1 because the page itself never overflows sideways.
2. **Phone table rule (#3, #4):** one scroll direction, frozen column at most 45% wide, a header that sticks to the page, otherwise cards. Apply it in the shared table components.
3. **Bottom safe area (#5, #12):** one bottom-inset token for every fixed element (bulk bar, toasts, sheets, notification cards), plus reserved page padding while a bar is shown.
4. **Focus return (#7, #8):** one shared helper that records the opener and returns focus to it on close; no empty focusable tab panels; Enter opens rows.
5. **Phone filters and chart actions (#6, #10):** a filter sheet and a "⋯" chart menu, hiding desktop-only actions on touch devices.
6. **Layout breakpoint (#13):** decide phone vs desktop by width, height and touch, not width alone.
7. **Tooling:** make ui-check's dark mode actually force the theme (the user's saved setting overrides the emulated one). Add a landscape check (844×390) and a cut-off-text check (from point 1).
