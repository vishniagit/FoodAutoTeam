# Доказательства P10b

Все живые экраны — свой API на копии `slimteam_stand`, личный вход дизайнера. Прототипы — неизменённый `lab/Editor.tsx`. Одинаковые тема, плотность comfort и размер viewport; высота 1000 px. Живой экран начинает с незаполненного шаблона; фотографию пользователь загружает сам. Имена и коды товаров взяты из API.

| Тема / ширина | P1 | Живой редактор |
|---|---|---|
| light / 1440 | [P1](p1-light-comfort-1440.png) | [Live](live-light-comfort-1440.png) |
| light / 1920 | [P1](p1-light-comfort-1920.png) | [Live](live-light-comfort-1920.png) |
| light / 390 | [P1](p1-light-comfort-390.png) | [Live](live-light-comfort-390.png) |
| dark / 1440 | [P1](p1-dark-comfort-1440.png) | [Live](live-dark-comfort-1440.png) |
| dark / 1920 | [P1](p1-dark-comfort-1920.png) | [Live](live-dark-comfort-1920.png) |
| dark / 390 | [P1](p1-dark-comfort-390.png) | [Live](live-dark-comfort-390.png) |

Остальные плотности: [light compact](live-light-compact-1440.png), [light spacious](live-light-spacious-1440.png), [dark compact](live-dark-compact-1440.png), [dark spacious](live-dark-spacious-1440.png). Всего 16 PNG.

- [pytest](pytest.txt): 57 passed, включая PostgreSQL и SSE.
- [Frontend](frontend.txt): TypeScript, lint, 76 vitest и чистая сборка.
- [Playwright](playwright.txt): 7 сценариев, все passed.
- [axe](axe.json): 6 сочетаний темы/плотности без нарушений.
- [Размеры и байты экспортов](exports.json): четыре файла; скачанные bytes и размеры проверены отдельно.
- [Сценарий версий](scenario.json): SKU, project id, v1/v2/v3 и длительность автоматизированного сценария.
- [Кэшированный переход](navigation.json): менее 200 мс.
- [30 слоёв](performance.json): интервалы requestAnimationFrame во время drag, p95 <25 мс; изменение координаты проверено.
- [Alembic](alembic.txt): read-only проверка стенда без новых миграций.

В автоматизированном ИИ-сценарии замоканы только готовность раннера и очередь / результат. Настоящий Codex на стенде выключен; реальной генерации не было. Файлы не содержат паролей или токенов.
