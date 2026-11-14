# Матрица прав

Сгенерировано из apps/api/security.py. Все проверки действуют на API; tenant_id определяется из аутентификации. Брендовые ограничения и индивидуальные переопределения ещё не реализованы.

| Роль | Права |
|---|---|
| Руководитель | approvals.configure, approvals.create, approvals.decide, approvals.read, audit.read, automation.write, catalog.read, catalog.write, compliance.read, compliance.write, content.read, content.write, crm.read, crm.write, design.read, design.write, finance.read, finance.write, ideas.read, ideas.write, integrations.read, integrations.write, notifications.read, procurement.order.write, procurement.read, procurement.write, quality.read, reviews.read, reviews.write, sales.read, sales.write, samples.read, samples.write, suppliers.read, suppliers.write, tasks.approve, tasks.read, tasks.write, team.read, team.write |
| Продакт-менеджер | approvals.create, approvals.decide, approvals.read, catalog.read, catalog.write, compliance.read, compliance.write, content.read, content.write, crm.read, crm.write, design.read, design.write, ideas.read, ideas.write, integrations.read, notifications.read, quality.read, reviews.read, reviews.write, sales.read, sales.write, samples.read, samples.write, suppliers.read, suppliers.write, tasks.read, tasks.write, team.read |
| Аналитик | approvals.create, approvals.decide, approvals.read, catalog.read, finance.read, ideas.read, ideas.write, integrations.read, notifications.read, quality.read, tasks.read, tasks.write, team.read |
| Закупщик | approvals.create, approvals.decide, approvals.read, catalog.read, integrations.read, notifications.read, procurement.order.write, procurement.read, procurement.write, quality.read, reviews.read, reviews.write, samples.read, samples.write, suppliers.read, suppliers.write, tasks.read, tasks.write, team.read |
| Логист | approvals.create, approvals.decide, approvals.read, catalog.read, compliance.read, compliance.write, integrations.read, notifications.read, procurement.read, procurement.write, quality.read, tasks.read, tasks.write, team.read |
| Дизайнер | approvals.create, approvals.decide, approvals.read, catalog.read, content.read, content.write, design.read, design.write, integrations.read, notifications.read, quality.read, tasks.read, tasks.write, team.read |
| Менеджер маркетплейсов | approvals.create, approvals.decide, approvals.read, catalog.read, crm.read, crm.write, integrations.read, notifications.read, quality.read, reviews.read, reviews.write, sales.read, sales.write, tasks.read, tasks.write, team.read |
| Финансист | approvals.create, approvals.decide, approvals.read, catalog.read, finance.read, finance.write, integrations.read, notifications.read, procurement.read, quality.read, suppliers.read, tasks.read, tasks.write, team.read |
| Администратор | approvals.configure, approvals.create, approvals.decide, approvals.read, audit.read, automation.write, catalog.read, catalog.write, compliance.read, compliance.write, content.read, content.write, crm.read, crm.write, design.read, design.write, finance.read, finance.write, ideas.read, ideas.write, integrations.read, integrations.write, notifications.read, procurement.order.write, procurement.read, procurement.write, quality.read, reviews.read, reviews.write, sales.read, sales.write, samples.read, samples.write, suppliers.read, suppliers.write, tasks.approve, tasks.read, tasks.write, team.read, team.write |
| Наблюдатель | approvals.read, catalog.read, compliance.read, content.read, integrations.read, notifications.read, quality.read, reviews.read, sales.read, tasks.read, team.read |

Себестоимость SKU: finance.read или catalog.write. В заказах цена видна финансам/руководству/закупщику; логист видит количества и приёмку. Финансовые отчёты не доступны наблюдателю/дизайнеру. Стадия approval не позволяет руководителю обходить роль текущего шага. Решение по заказу и идее принимает руководитель.

Роль viewer не получает новую финансовую область по умолчанию. Добавляя новые domains, явно назначать read/write вместо универсального «read all».

Управление сотрудниками: team.write только руководителю/администратору. Назначение другого исполнителя или снятие назначения — только им; сотрудник берёт свободную задачу своей роли на себя, если ID входа связан с активным профилем. Изменение назначенной задачи — исполнитель либо руководитель/администратор. Subject виден в реестре только team.write; справочник не выдаёт новые права SSO.

CRM доступна руководству, продакту и менеджеру маркетплейсов. Изменение сделки — роль владельца и назначенный сотрудник либо руководство. Студия доступна дизайнеру, продакту и руководству; дизайнер отправляет макет, утверждает/возвращает продакт или руководство. Приватные изображения проверяют tenant и design.read.

Образцы: read/write закупщику, продакту и руководству. Операционные этапы — закупщик/назначенный сотрудник или руководство; окончательное решение — продакт/руководство. Переназначение — только head/admin. Отчёт нагрузки требует tasks.read и team.read и сохраняет видимость доски задач.

## v0.9

Договоры используют suppliers.read/write: финансист читает, закупщик/продакт/руководитель/администратор создают и редактируют; approve/reject/sign только head/admin. Карантин использует procurement.read/write, без финансовых полей. Настройки уведомлений доступны каждой роли только для собственного subject+tenant; сводка использует существующую видимость уведомлений по ролям.

## v0.10

Списания читаются procurement.read, создаются procurement.write; решения/фиксация исполнения только head/admin. Calendar preview читается tasks.read, настройки team.write (head/admin). Пищевые сведения catalog.read/write; архивные SKU неизменяемы. Рабочий SLA доступен при создании типовой задачи с теми же ограничениями роли/назначения.

## v0.11

Связанный review требует approvals.create и права записи соответствующего домена; список/решение дополнительно проверяют доменное чтение. Каждая роль маршрута должна читать объект. Снимок заказа маскирует стоимость для логиста; роль из чужого домена не получает доступ к тексту договора. Внутренний review не выдаёт права на отдельное подписание/заказ/публикацию. Категория task.halfway регулирует выделение в личной сводке.

## v0.12

Политики обязательных согласований меняют head/admin (approvals.configure); чтение дополнительно ограничено правом домена. Активная политика не даёт исполнителю новые права. Нормативы меняют head/admin (team.write), видимость типов и оценки совпадает с доступными задачами.

## Решение владельца: тексты покупателей в Codex (14.11.2026, PA2)

Владелец полностью снял запрет на передачу текстов отзывов и вопросов покупателей
в Codex для подготовки ответов. Задачи `review_reply` и `question_answer` используют
подписку Codex через существующую очередь `ai_jobs` и шлюз, с классификацией
`internal` для этой явно разрешённой цели. Передаются только текст, оценка и факты
карточки товара; идентификаторы покупателей и служебные данные кабинетов не нужны.
Общее ограничение шлюза на другие задачи класса `pd` остаётся в силе.

Черновик виден запросившему сотруднику с `reviews.write`. Передача в кабинет
требует явного подтверждения текста человеком и создаёт только `mp_actions`
в статусе `draft`: ни создание ИИ-черновика, ни `/v3/feedback/send` не отправляют
ответ на площадку. Для зарплатных данных по-прежнему обязателен личный
`cash_payroll_grants`, включая роли `head` и `admin`.
