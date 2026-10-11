# v56 · Вопросы и диалоги покупателей — локальная подготовка

Статус: проект контракта; самостоятельная metadata, неподключённые router/UI и шаблон вне `migrations/versions`. Рабочая база не изменяется. Исходные 09.4/12.5 задают требования, а не подтверждают доступ к площадкам, SLA компании или качество AI.

## Границы

`Review` остаётся отзывом с оценкой. Новые `BuyerThread`, `BuyerMessage`, `BuyerThreadEvent` представляют отдельно вручную зарегистрированные вопросы/диалоги WB/Ozon. Внешних сообщений, публикации и AI-вызова нет; явные поля личности/профиля покупателя отсутствуют. До сохранения сообщений локальный фильтр заменяет обнаруживаемые email и телефоны. Это не полное обезличивание: ФИО, адреса и непризнанные формы контактов могут остаться в тексте. ФИО/адрес/номер заказа вводить запрещено; реальных персональных данных в проверочных сценариях нет. Исходный текст до фильтра не сохраняется и не логируется.

Состояния `new`, `draft`, `internally_recorded`, `escalated`, `closed`. `internally_recorded` означает ручную запись ответа в локальный журнал, никогда `sent`. Черновик не является ответом/доставкой. Закрытие — локальная административная отметка с причиной; оно не доказывает ответ площадки. История отдельно различает `draft_saved`, `reply_recorded`, `buyer_message_recorded`, `escalated`, `closed`, `reopened`. Опасные слова в любом входящем сообщении фиксируют sticky safety flag; режим без автоответов действует всегда. Эскалация создаёт внутренние задачи buyer/PM атомарно и без покупательского текста в title/outbox/audit; историю/задачи нельзя использовать как доказательство внешней коммуникации.

## Источники, дедупликация и CAS

Автор задаёт площадку, tenant SKU, вид `question|dialogue`, ручные `source_id`, `source_ref` и aware `received_at` (2000–2100, не позже now). Source ref — короткое текстовое основание, без URL/секретов/профилей. Уникальность `(tenant, channel, kind, source_id)` постоянна. Source id — непрозрачный код источника, не телефон/email. Повтор идентичного авторского тела UUID возвращает старую неизменяемую квитанцию; несовпадающее тело/использованная identity — 409. Бизнес-поля для хеша нормализуются и обезличиваются перед хранением; сырой ввод не сохраняется/не логируется.

Новая реплика имеет свой ручной source id с уникальностью `(tenant, thread, direction, source_id)`. Сообщения и события append-only. Thread хранит версию/CAS, текущий draft (не сообщение), sticky safety, первую дату начала SLA/ответа, состояния и хеш цепочки. Все actions требуют StrictInt expected version и UUID; сообщение, событие, CAS, task/audit/outbox меняются одной транзакцией. SQLite writer lease до первого чтения; PostgreSQL thread row lock перед проверкой текущего source/CAS. Source SKU читается tenant-scoped минимальной проекцией, цены/себестоимость не выбираются. Старый replay не откатывает текущее состояние и не заявляет source_current.

## SLA без выдуманного стандарта

SLA можно оставить неизвестным: `sla:null`, due_at/null, overdue/null и причина `company_sla_not_declared`; неизвестное не равно отсутствию просрочки. При создании автор явно выбирает `elapsed` с минутами 1..100000 и ручным `source_ref`, либо `business_calendar` с теми же минутами и точной **сохранённой** Calendar version/hash. Version0/default calendar не принимается как установленный компанией. Предпросмотр календаря даёт hash; запись revalidates version/hash под блокировкой строки. Используется существующий calculate_deadline; frozen settings без будущего перечитывания, horizon366 и overflow failclosed.

База SLA: первый зарегистрированный входящий вопрос → первая вручную зарегистрированная реплика ответа. Последующие сообщения не переписывают срок первого ответа; отдельные SLA каждой реплики/реального inbox будут следующим контрактом. Хранятся aware UTC даты, calendar timezone/settings/version/hash и declaration source. Изменение текущего календаря не меняет существующий due_at. Сроки внутренних safety-задач используют существующий механизм задач и не являются клиентским SLA переписки. Ручное закрытие не делает неотвеченную переписку своевременно отвеченной. В summary separate `open_due_overdue`, `unanswered_closed`, `sla_unknown`, `response_time_known`; это локальные зарегистрированные факты, не метрики площадки/активной работы.

## Доступы

Все чтения `reviews.read`: marketplace_manager/product_manager/buyer/head/admin/viewer. Записи `reviews.write`: marketplace_manager/product_manager/buyer/head/admin. Нет роли покупателя/внешнего пользователя. Эскалация не меняет право на чтение. Config SLA задаётся явно на thread, общая policy/внешние стандарты не создаются по умолчанию. PII-scrub применяется также к черновику, ответу, причинам и source refs. Actor сохраняется в аудит/события как внутренняя identity; списки не показывают Employee.subject и покупательских данных. Role targets только buyer/product_manager, определены существующей безопасной эскалацией отзывов, не RACI компании.

## Подготовительный API

- `GET /buyer-conversations/options`: виды/площадки, права, сохранённый calendar metadata/version/hash или missing; без defaults как фактов.
- `POST /buyer-conversations`: `{channel,kind,sku_id,source_id,source_ref,received_at,text,sla:null|{basis,minutes,source_ref,calendar_version?,calendar_hash?},idempotency_key:UUID}`.
- `GET /buyer-conversations/page`: limit25/max100, cursor2048, q120 literal, channel/kind/status/sku_id/safety фильтры; metadata без полного текста/JSON/actor.
- `GET /buyer-conversations/summary`: SQL counts текущих зарегистрированных threads, unknown SLA отдельным числом; samefilters, as_of/no external freshness.
- `GET /buyer-conversations/{id}`: capped exact current (draft nullable, source/SLA/rights/source_state); все строки escaped клиентом.
- `POST /buyer-conversations/{id}/actions`: `{version,action,draft?|text?|source_id?|source_ref?|occurred_at?|reason?,idempotency_key:UUID}`; строгие action-specific поля, неизвестные запрещены.
- `GET /buyer-conversations/{id}/messages-page`: metadata25 без текста; `GET /.../messages/{id}` bounded exact.
- `GET /buyer-conversations/{id}/history-page`: metadata25; `GET /.../history/{id}` capped immutable exact + selected/predecessor integrity, не full-chain claim.

Text/draft max4000; source refs3..500; reason3..1000; event snapshot64KiB; cumulative per-thread append1000 records, cap refuses further writes explicitly (не частичная история). Все list queries scalar projections, exact SQL byte preflight, scopes actor/tenant/currentrights/cursor filters. Текущее состояние (status/safety/draft/SLA/due/first reply) и chain_hash обязаны совпасть с проверенным latest snapshot перед exact-чтением и CAS. Unknown/corrupt snapshot failclosed, никаких raw JSON dumps в UI. История монотонных версий не восстанавливает старые реальные чаты.

## Проверки и следующая интеграция

Изолированные SQLite/native-aware проверки: tenant/roles, PII сохранение/аудит, точная identity+UUID, stale CAS, immutable SQL guards, задача rollback, safety sticky, no external-send path, календарный source/hash и frozen deadline, неизвестный SLA, ответ/закрытие и overdue null, page caps/late context/unknown retries. Эти проверки не подтверждают 90% тегирования на 200 размеченных примерах. Для всей 09.4/12.5 ещё нужны реальные правила бренда/SLA, размеченный eval, адаптеры/кабинеты/согласование отправки и unified отзывы+questions UI; текущая подготовка не заменяет эти требования.

Подготовительные файлы: `buyer_conversation_models.py` использует отдельную `ConversationBase`; `services/buyer_conversations.py`, `domains/buyer_conversations.py` не зарегистрированы в основном приложении. Explicit SQL шаблон `scripts/migration_templates/buyer_conversations.py` создаёт только три таблицы, защищает сообщения/события UPDATE/DELETE и первоначальный источник/SLA thread, отказывается от downgrade при любых сохранённых данных. Actual migration/head отсутствует.

Standalone UI `BuyerConversationsWorkspace` имеет props `{user,notify?}` и ещё не подключён. Площадка и вид источника не выбраны по умолчанию; SKU выбирается явно через bounded25 picker при reviews.write+catalog.read. Читатели reviews.read без catalog.read читают журнал без выбора каталога/формы регистрации; вопросы/реплики/история читаются metadata25 и exact, фильтры платформы/вида/статуса/безопасности применяются вручную. SQL счётчики неизвестного SLA/локальной просрочки отдельно от числа элементов страницы. Неопределённый POST удерживает исходное тело+UUID (включая 429/5xx); подтверждённое действие требует успешного перечитывания current/messages/history/list/summary до разблокировки. Ни одного внешнего сообщения/доставки эта операция не подтверждает.

Срез проверок 2026-10-06: 29 SQLite PASS / 2 native skipped в обычном запуске; отдельно 2 actual PostgreSQL PASS (1.68 s, собственная UUID schema, immutable SQL/downgrade и конкурирующий calendar writer `55P03`). UI 18 PASS (2.28 s), TypeScript PASS, scoped ESLint 2 files/0 errors/0 warnings, targeted Ruff clean. Проверки созданы после collection full53 и не включаются в его результат. PG сервер оставлен работающим; рабочая база/общая metadata/env/main не менялись. Независимая ревизия подготовки ещё ожидается.
