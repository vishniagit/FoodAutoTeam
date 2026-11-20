# MS4b — продолжение MS4

Предыдущий запуск Codex по MS4 оборвался примерно через 10 минут без отчёта. Задание то же — docs/platform/briefs/MS4.md, правила те же.

В рабочем дереве уже есть незавершённые изменения: connectors/promo_items.py, services/promo_capture.py, explain/promo_margin.py, миграция ms4a1b2c3d4e и правки в marketplace_work, price_rules, marketplace_promo_rules, mp_action_safety, platform_autopilot.

1. Сначала просмотри git diff и новые файлы. Сохрани то, что сделано верно, остальное доведи.
2. Затем выполни весь пакет MS4 и все проверки из брифа.
3. Отчёт — docs/platform/reports/MS4.md.

Порты стенда 13252 и 13253 перед запуском проверь через ss -ltn. Если они заняты процессами из Foodautoteam-wt/MS4, останови эти процессы.
