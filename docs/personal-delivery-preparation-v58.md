# v58: подготовка персональной внутренней очереди

Модуль изолирован: `PersonalDeliveryBase` не зарегистрирована в общей metadata,
router не подключён, worker не изменён, actual Alembic revision отсутствует.
Подготовка не означает доставку внешним каналом, подтверждение push или production.

## Граница первой реализации

Поддерживаются только `task.halfway`, `task.overdue`, `task.escalation` из Notification,
с фактической tenant Task и источником `stock_low`, `design_review`, `contract_review`,
`crm_followup`, `finance_payout_mismatch`. Остальные виды/источники недоступны; названия
и роли не используются для угадывания классификации. Не обещается охват всех уведомлений.

Личность: подтверждённый actor.id (OIDC subject) равен непустому Employee.subject
того же tenant, профиль активен. Демо-сессия с общим subject роли запрещена. Admin
не получает чужую очередь. Для API права вычисляются как пересечение доверенных
session roles и текущих Employee.roles; для worker дополнительно используются
роли, фактически разрешённые при явном сохранении подписки. Новые Employee.roles
не предоставляют право автоматически через старую подписку.

Подписка выключена, пока пользователь явно не сохранит enabled=true с CAS/UUID.
Параметры: конечные kinds, IANA timezone, две различные quiet-границы либо обе null,
delay 0–1440 минут, opt-in неназначенных задач своей роли. Назначенные задачи требуют
Task.assignee_id == точный Employee.id; совпадение имени или роли недостаточно.
Финансовый источник либо Task.role=finance требует текущего finance.read до SQL
проекции title. Source title читается только из текущего разрешённого Notification,
с SQL byte cap 1024. Изменённый hash не выдаётся как старый исторический текст.

## API и транзакции

Префикс `/personal-delivery`: GET/PUT `/policy`, GET `/queue` (25/страницу),
GET `/queue/{id}`, POST `/queue/{id}/read` с version/UUID,
GET `/history` (25/страницу), GET `/history/{id}` (metadata snapshot до 16 KiB,
SQL cap до decode, SHA проверка). История не сохраняет title/subject/финансовые суммы.
Queue cursor связан с tenant/actor/current roles/Employee.version. История и очередь
читаются только владельцем; чужой exact ID — 404.

Три таблицы: mutable policy, mutable personal delivery, append-only metadata event.
Notification.read_at/read_by и общие acknowledgement не меняются. Delivery unique
по tenant/Employee/Notification/exact source hash. Отмена по выключению подписки
не возрождает тот же неизменённый источник после нового включения; новая редакция
источника может создать отдельную запись. Это отдельная очередь, не переименование
общей роли.

Lock order Policy → Employee → Task → Notification; доставка и immutable event
записываются в одной транзакции caller. Worker не коммитит самостоятельно. PostgreSQL
Policy FOR UPDATE SKIP LOCKED и SQLite write lease ограничивают конкуренцию. Tick
ограничен 25 подписками, 25 candidate источниками на подписку и 100 переходами;
есть явная continuation metadata. Delay рассчитывается от времени наблюдения,
не от старой даты Notification. Quiet boundary обходится по UTC-минутам с IANA
timezone, поэтому DST gap/fold не превращается в несуществующее локальное время.

## Проверки и незавершённость

Первоначальный targeted SQLite/API набор: 20 passed. Первый общий прогон v57
остановлен root после двух ошибок исторических metadata-fixture; этот запуск не
подтверждает полный v57. После снятия freeze самостоятельные проверки v58 повторены:
31 passed (26 SQLite/API + 5 actual native PostgreSQL), Ruff 6 файлов проходит.
Это не общий backend-прогон и не регистрация v58 в приложении.

Финальная frozen DDL подготовка добавляет 18 SQLite/native случаев: 49 targeted
backend tests проходят. `scripts/migration_templates/personal_delivery_frozen.py`
не импортирует application models/metadata, отражённая схема совпадает с финальными
тремя таблицами (включая financial flags и policy-version head index), empty
downgrade/reupgrade проходит, любая заполненная таблица блокирует DROP. SQL insert
guard проверяет snapshot.financial boolean и его равенство Event.financial;
exact/replay также сверяют эту классификацию вместе с SHA. Инструкция подключения:
`docs/personal-delivery-integration-checklist-v58.md`.

В первом post-collection native наборе 4 проверки прошли, 1 выявила continuation
defect: при исчерпании budget next_policy_id указывал на конец выбранной пачки.
Ошибка исправлена и native набор 5/5 проходит: два worker без дубликатов, CAS-гонка,
отзыв роли с отменой, SQL append-only guard, пустой downgrade/reupgrade и continuation.
Регрессия с реальным budget 100 и пятью получателями × 26 источников создаёт ровно
130 записей за три bounded tick, без пропущенного получателя/остатка.

Если budget исчерпан внутри подписки, результат содержит next_policy_id фактически
посещённой подписки и resume_current_policy=true; следующий вызов использует
tick(resume_id=next_policy_id), включительно. Обычная полная пачка использует
tick(after_id=next_policy_id), исключительно; оба параметра вместе запрещены.
Возврат next_policy_id=null после полной пачки означает конец текущего обхода,
следующий цикл начинается заново. Нет утверждения о полном обходе за один tick.

Current policy дополнительно сверяется с текущим immutable configured Event:
policy_version, settings, subject_hash, trusted_roles и проверенный snapshot SHA.
Неподтверждённое текущее основание не выдаёт title и не разрешает перезапись из
пустых настроек. Источник включает due/start/SLA hash; obsolete overdue с будущим
deadline и future Notification недоступны, halfway перепроверяет текущий SLA.

Отзыв финансовых прав скрывает и косвенные private hashes: queue source_hash=null
при недоступном текущем источнике; финансовые Delivery/Event имеют замороженный
классификатор. List history использует SQL CASE для snapshot_hash, exact financial
event без текущего finance.read возвращает restricted/null до decode; повтор старого
financial read UUID без текущего права — 403 до загрузки snapshot. Subject, суммы
и исходный title в immutable событии не сохраняются.

Самостоятельный `PersonalDeliveryWorkspace` и scoped CSS не подключены к main.
16 UI tests, TypeScript и ESLint 2 файла (0/0) проходят: демо без запросов, verified
self до загрузки текста, явный opt-in/CAS, личное чтение без shared ack,
неизвестный UUID блокирует reread и допускает только одинаковое тело, подтверждённая
запись требует успешного перечитывания подписки/очереди/истории, stale reference/
mutable permission ответы отбрасываются, invalid immutable response скрыт.

Нужны независимый review privacy/locks/caps, frozen explicit DDL/actual migration
proof и отдельное разрешение на регистрацию/worker/main. Никаких live-доставок,
сохранённых пользовательских подписок или внешних сообщений при подготовке нет.
