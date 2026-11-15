# Свидетельства P16

Источник положительных браузерных сценариев — изолированная временная SQLite-база, три реальных стендовых аккаунта, API из данного worktree. Маркетплейсы, Telegram и Codex не вызываются. Общая PostgreSQL-копия прочитана отдельно, без изменений.

| Новый экран | 1440 light comfort | 1920 dark spacious | 390 |
|---|---|---|---|
| Правила задач | [PNG](rules-light-comfort-1440.png) | [PNG](rules-dark-spacious-1920.png) | [PNG](rules-390.png) |
| Шаблоны | [PNG](templates-light-comfort-1440.png) | [PNG](templates-dark-spacious-1920.png) | [PNG](templates-390.png) |
| Повторы | [PNG](recurring-light-comfort-1440.png) | [PNG](recurring-dark-spacious-1920.png) | [PNG](recurring-390.png) |
| Согласования | [PNG](approvals-light-comfort-1440.png) | [PNG](approvals-dark-spacious-1920.png) | [PNG](approvals-390.png) |
| Календарь | [PNG](calendar-light-comfort-1440.png) | [PNG](calendar-dark-spacious-1920.png) | [PNG](calendar-390.png) |

Дополнительно: [прогон правила](rule-trial-1440.png), [ближайший прототип P1 — задачи](P1-tasks-light-comfort-1440.png).

- [axe.json](axe.json) — 30 проверок содержимого P16, 0 нарушений.
- [axe-full-shell.json](axe-full-shell.json) — отдельный результат всей оболочки: две существующие ошибки accessible name, вне P16.
- [performance.json](performance.json) — переключение из кэша и время ответа витрины на локальных данных.
- [stand-readonly.json](stand-readonly.json) — инвентаризация общей PostgreSQL-копии и ожидаемая необходимость миграции P16.
- [postgres.json](postgres.json) — успешный roundtrip и read-only `alembic check` во временном PostgreSQL 18.
- [legacy-status.json](legacy-status.json) — недоступные старые экраны; пары снимков требуют восстановления аудит-стенда владельцем.

[cleanup.json](cleanup.json) — удаление временных файлов и доступность портов 13116/13117 после завершения.
