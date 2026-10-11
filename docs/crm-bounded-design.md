# Подготовка ограниченных чтений CRM

Это самостоятельная backend-подготовка после frozen v41 collection. Новый router не подключён в основной runtime; существующие CRM writes, UI, модели и миграции не менялись. Проверки этой подготовки не входят в ранее запущенный full v41.

Файлы: `apps/api/domains/crm_reads.py`, `apps/api/services/crm_reads.py`, `tests/test_crm_bounded_reads.py`.

## Контракт

Все маршруты требуют текущего `crm.read`, tenant проверяется в каждом SQL/связи; `Cache-Control: no-store`. Денежные поля сделок сохраняют прежнее право CRM, без добавления `finance.read` или права закупщика. Серверные проверки существующих writes продолжают быть окончательными.

- `GET /crm/customers-page?q&active=all|true|false&limit=25&cursor`: metadata клиентов — id/name/company/active/version/created_at/updated_at; без email/phone/note.
- `GET /crm/customers/{id}`: точная карточка клиента, включая прежние контакты/source/note. Отдельный GET не меняет версию; PUT прежнего API проверяет CAS.
- `GET /crm/customer-options?q&active=true&limit=25&cursor`: явный выбор активного клиента; можно запросить inactive/all для просмотра. Metadata без контактов и заметки.
- `GET /crm/customer-options/{id}`: id/name/company/active/version/selectable; неактивный выбранный клиент остаётся читаемым, но selectable=false. Прежний PUT сделки разрешает сохранить уже существующего архивного клиента — это не заменяется общим запретом.
- `GET /crm/deals-page?q&stage&owner_role&customer_id&limit=25&cursor`: id/customer_id/title/amount/stage/owner_role/assignee_id/expected_on/version/created_at/updated_at + customer_name/customer_active/assignee_name/can_update/parent_links_complete. Без loss_reason и полного профиля сотрудника. owner_role — product_manager/marketplace_manager; stage — шесть существующих стадий. q буквально ищет название сделки и имя/компанию связанного клиента.
- `GET /crm/deals/{id}`: те же поля + loss_reason для конкретного редактирования. Текущие права can_update считаются по назначению, активному сотруднику, его роли и фактическому subject; subject наружу не возвращается. head/admin сохраняют прежний доступ. Несуществующая/чужая связь не раскрывает имя, parent_links_complete=false.
- `GET /crm/deals-report`: независимые SQL total/stages/unknown_stage_count/open_amount/won_amount/currency=RUB; scope=tenant_all_deals, filters_applied=false. Не выдаётся за сумму карточек текущей страницы или causal business-effect. PostgreSQL использует native numeric SUM. SQLite использует connection-local constant-memory Decimal aggregate, повторяющий Numeric(…,2) чтение каждой сохранённой суммы, чтобы binary-float SUM не терял центы; полные строки не материализуются. Формула и Decimal округление совпадают с прежними totals: открытые — все стадии кроме won/lost; won отдельно.
- `GET /crm/deals/{id}/activities-page?kind&limit=25&cursor`: id/kind/created_at/text_excerpt≤200/text_truncated/has_task_reference/task_id/task_title/task_status/task_visibility. Без полного text/actor. Связанная Task читается одним tenant+visibility-filtered JOIN, без N+1 и полного Task ORM. Скрытая/неизвестная/чужая задача не различаются: not_visible_or_unavailable; отсутствие ссылки — none.
- `GET /crm/deals/{id}/activities/{activity_id}`: явный полный текст и прежний actor для конкретного CRM события; ссылка ограничена тем же tenant/deal и task visibility. Подмена deal/id возвращает 404.

Page envelope: items/limit/next_cursor/has_more/as_of/cursor_signed=false/consistency=created_at_upper_bound_current_rows_not_snapshot. Размер 25 по умолчанию, максимум100. Cursor привязан к tenant/actor/текущим ролям и permissions/всем фильтрам/родителю. Это несигнированный bookmark, не авторизация и не frozen snapshot: current поля/стадии могут измениться между страницами. Новые записи после as_of не включаются.

## Следующая frontend-интеграция

После отдельного root GO: вкладки клиентов и сделок читают страницы; глобальные totals/счётчики стадий явно подписаны отдельно. Редактор открывает точный GET, сохраняет исходную полученную version и не обновляет её автоматически. Создание сделки использует отдельный customer picker без первого автоматического выбора. История событий постраничная, полный текст — по явной кнопке. Существующие employee-options выбор/queue, PUT/PATCH/POST body и существующий owner ACL сохраняются. Замена всего прежнего kanban первым page25 без указания неполноты недопустима.

Ни Bitrix24, ни внешние сообщения/записи не подключаются. Подготовка не означает приёмку CRM или всей версии v41. Legacy full-array маршруты оставлены для совместимости до контролируемой frontend-замены.


## Проверка подготовки

Изолированный focused SQLite/HTTP набор: 23 passed, 1 native skip за 20.10s. Отдельный native PostgreSQL тест на root-owned session15428: 1 passed за 1.86s; тест создал и удалил только собственную UUID-schema. Ruff трёх новых Python-файлов прошёл. Это результаты новой подготовки, а не full v41, production CRM или frontend-проверка.

Проверены более1001 клиента/точный выбор вне страницы, каждый доступный deal/activity page без повторов, буквальный поиск с кириллицей и %_, скрытые foreign parents/tasks, права/назначения/subject privacy, два bounded SELECT для deal/activity страницы, CAS прежних writes, созданные после as_of записи и cursor fingerprint по actor/filters/parent. Large-cent SQLite regression сравнивает SQL aggregate с суммой каждого реально сохранённого Decimal, без потери центов от binary-float SUM.
