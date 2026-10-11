# v58: подготовленный контракт подключения

Этот документ — инструкция для следующей интеграции. Общая Base/env/main/worker,
actual revision и live-схема пока не изменены владельцем v58.

## Файлы и схема

- `apps/api/personal_delivery_models.py`: самостоятельная PersonalDeliveryBase;
  PersonalDeliveryPolicy, PersonalDelivery, PersonalDeliveryEvent.
- `apps/api/services/personal_delivery.py`: authorize-self, configure/read,
  bounded source resolver, quiet scheduling, atomic tick.
- `apps/api/domains/personal_delivery.py`: router `/personal-delivery`.
- `scripts/migration_templates/personal_delivery_frozen.py`: frozen explicit
  `install(op)` / `remove(op)`; без импорта моделей и без общей metadata.
  `upgrade(connection)` / `downgrade(connection)` — только isolated proof wrappers.
- `scripts/migration_templates/personal_delivery.py`: прежний scoped prototype
  (только own TABLES), не использовать вместо frozen DDL в actual revision.
- `apps/web/components/PersonalDeliveryWorkspace.tsx` и module.css:
  props `{user: User, notify?: (text: string) => void}`, без main mount.

Actual revision должен получить настоящий parent от root, скопировать reviewed
frozen DDL и сохранить populated downgrade guard перед любым DROP. Таблицы точно:
`personal_delivery_policies`, `personal_deliveries`, `personal_delivery_events`.
Event содержит policy_version/financial и индекс current-policy-head. Delivery
содержит source_financial. Event.snapshot включает financial; SQL insert guard
сверяет тип boolean и равенство frozen financial column, ограничивает JSON 16 KiB.
ORM/SQL update/delete Event запрещены. Снимок не содержит title, subject, суммы.

До подключения переключить alias на общую Base и зарегистрировать только модуль
моделей в env, затем проверить actual schema drift и миграции на копии. Isolated
tests должны создавать только свои таблицы, а frozen compare — собственные три
Table.to_metadata, чтобы alias не создавал/не удалял всю application schema.
Дополнить historical metadata exclusions и restore/roundtrip fixture явно.
Ничего не backfill из общих Notification; opt-in по умолчанию отсутствует/выключен.

## API / frontend

Router зарегистрировать отдельно. Эндпоинты:

| Метод | Путь | Тело/результат |
|---|---|---|
| GET | `/personal-delivery/policy` | версия 0 disabled при отсутствии; verified-self metadata |
| PUT | `/personal-delivery/policy` | Configure: version, enabled, kinds, timezone, quiet_start/end, delay_minutes, include_unassigned, UUID |
| GET | `/personal-delivery/queue?limit=25&cursor=…` | текущая личная страница; title только current ACL/source/времени |
| GET | `/personal-delivery/queue/{id}` | чужой ID 404; unavailable title/hash null |
| POST | `/personal-delivery/queue/{id}/read` | `{version,idempotency_key}`; личный CAS, shared ack не изменяется |
| GET | `/personal-delivery/history?limit=25&cursor=…` | личные metadata; financial snapshot hash только finance.read |
| GET | `/personal-delivery/history/{id}` | verified bounded snapshot либо restricted/null до decode |

Не передавать employee_id/subject из frontend. Все API сначала вызывают
`self_actor(db,user)`: настоящий actor.id, non-demo, точный active Employee.subject
того же tenant. API permissions выводятся из trusted session roles ∩ current
Employee.roles; глобальные security.actor/enabled_actor не расширять и не подменять.
Role admin не даёт admin-other маршрута. Cursor связан с narrowed roles и версией
Employee. Financial exact/replay проверяет frozen classifier и текущий finance.read
до snapshot projection. Queue hash проецируется отдельно после current source ACL.

UI навигация возможна с notifications.read; демо показывает явную недоступность
без запросов. Реальная self-привязка проверяется сервером до queue/history GET.
Настройки читаются вручную, disabled не включается автоматически. Unknown write
сохраняет исходное тело/UUID, запрещает reread; successful commit требует успешного
перечитывания policy + queue + history до следующей записи. Ни email/SMS/push,
ни общие role read_at, ни Task status UI не меняет.

## Worker: транзакция и продолжение

Использовать отдельную короткую Session после завершения старой worker transaction.
Не вызывать tick, уже удерживая Task/Notification/Employee/Supplier locks другого
потока. Порядок внутри: Policy → Employee → Task → Notification. Worker не получает
фиктивный actor admin: `worker_actor` пересекает роли opt-in snapshot с current
Employee.roles и проверяет subject_hash/active/immutable config head.

Сервис API: `tick(db, at=None, after_id=None, resume_id=None)`. Он не коммитит.
Caller выполняет commit доставки+immutable Event вместе; при исключении rollback
всего tick и не обновляет continuation. Нельзя отдельно commit Delivery до Event.

```python
# Псевдокод caller; не зарегистрированный worker в текущей реализации.
with Session(engine) as db:
    result = tick(db, at=utc_now, **continuation)
    db.commit()
if result['next_policy_id'] is None:
    continuation = {}  # следующий цикл заново, не доказательство полной доставки
elif result['resume_current_policy']:
    continuation = {'resume_id': result['next_policy_id']}  # включительно
else:
    continuation = {'after_id': result['next_policy_id']}   # исключительно
```

Значения after_id/resume_id вместе запрещены. При исчерпании 100 transitions
нужно inclusive resume текущей подписки, иначе теряются её оставшиеся источники.
25 recipients/25 candidate sources не означают полный обход за tick. SKIP LOCKED
подписка будет рассмотрена после следующего цикла; процесс-local continuation
не является распределённым checkpoint. Restart/reset cursor безопасен благодаря
unique tenant/Employee/Notification/exact source hash и Policy row lock.
Не сохранять этот cursor в Rule.config_version или менять opt-in через bookkeeping.

## Перед фактическим включением

### Свежая политика доступа v60 в worker

`worker_actor` разрешает текущую AccessPolicy по точному Employee.subject и
пересечению ролей сохранённого opt-in с текущим Employee. Заблокированная,
ограниченная по товарам или повреждённая политика делает источник недоступным;
denies notifications.read/finance.read сохраняются до чтения title/hash.
Employee и политика не добавляют отсутствовавшие в opt-in роли.

Порядок worker: PersonalDeliveryPolicy → advisory AccessPolicy lease/AccessPolicy
→ Employee → Task → Notification. Первый Employee read только устанавливает
идентичность; после lease выполняется locked reread с проверкой exact subject.
Это совместимо с AccessPolicy writer (AccessPolicy → Employee) и не удерживает
Employee во время ожидания AccessPolicy. Lease защищает также отсутствие политики
от конкурентного INSERT; worker держит её до commit/rollback вызывающего tick.
HTTP-контекст разрешается отдельно на границе каждого проверенного запроса;
worker не использует закешированный request context. Отсутствие таблиц политики
или SQL-сбой не являются основанием вернуться к seed permissions.

Повторить actual migration SQLite/native PG, zero drift/downgrade заполненных таблиц,
isolation/caps/financial-revoke, два worker, rollback/Event atomicity, DST и
100-budget continuation. Затем full backend/frontend/build и readonly browser
proof. Production acceptance для реального OIDC subject/Employee остаётся
отдельной проверкой: общий демо subject не доказывает personal delivery.

Подготовленные proof: `tests/test_personal_delivery.py` (26),
`tests/test_personal_delivery_postgres.py` (5),
`tests/test_personal_delivery_frozen.py` (18 SQLite/native cases).
Всего 49 targeted backend tests passed; 16 frontend tests, TS/scoped ESLint 0/0.
Это самостоятельные проверки, их нельзя складывать с full cohort как отдельные
непересекающиеся проверки или заявлять, что actual integration уже выполнена.
