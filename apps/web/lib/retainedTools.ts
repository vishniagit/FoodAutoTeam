import type {User} from './types';
export type RetainedTool={id:string;label:string;space:string;spaceLabel:string;root:string;permission:string|null;href:string;retained:boolean};
export const retainedTools:RetainedTool[]=[
 {
  "id": "personal-delivery",
  "label": "Личная очередь уведомлений",
  "space": "home",
  "spaceLabel": "Моё пространство",
  "root": "/",
  "permission": "notifications.read",
  "href": "/tools/personal-delivery",
  "retained": true
 },
 {
  "id": "overview",
  "label": "Мой день",
  "space": "home",
  "spaceLabel": "Моё пространство",
  "root": "/",
  "permission": "tasks.read",
  "href": "/",
  "retained": false
 },
 {
  "id": "notifications",
  "label": "Уведомления",
  "space": "home",
  "spaceLabel": "Моё пространство",
  "root": "/",
  "permission": "notifications.read",
  "href": "/settings/notifications?notifications=open",
  "retained": false
 },
 {
  "id": "team-digests",
  "label": "Дайджесты команды",
  "space": "home",
  "spaceLabel": "Моё пространство",
  "root": "/",
  "permission": "notifications.read",
  "href": "/tools/team-digests",
  "retained": true
 },
 {
  "id": "tasks",
  "label": "Командная работа",
  "space": "tasks",
  "spaceLabel": "Задачи",
  "root": "/tasks",
  "permission": "tasks.read",
  "href": "/tasks",
  "retained": false
 },
 {
  "id": "task-types",
  "label": "Шаблоны задач",
  "space": "tasks",
  "spaceLabel": "Задачи",
  "root": "/tasks",
  "permission": "tasks.read",
  "href": "/tasks/templates",
  "retained": false
 },
 {
  "id": "approvals",
  "label": "Согласования",
  "space": "tasks",
  "spaceLabel": "Задачи",
  "root": "/tasks",
  "permission": "approvals.read",
  "href": "/tasks/approvals",
  "retained": false
 },
 {
  "id": "calendar",
  "label": "Рабочий календарь",
  "space": "tasks",
  "spaceLabel": "Задачи",
  "root": "/tasks",
  "permission": "tasks.read",
  "href": "/settings/calendar",
  "retained": false
 },
 {
  "id": "task-transitions",
  "label": "История переходов задач",
  "space": "tasks",
  "spaceLabel": "Задачи",
  "root": "/tasks",
  "permission": "tasks.read",
  "href": "/tools/task-transitions",
  "retained": true
 },
 {
  "id": "marketplace-offers",
  "label": "Сопоставление товаров WB / Ozon",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/products/quality",
  "retained": false
 },
 {
  "id": "catalog",
  "label": "Каталог товаров",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/products",
  "retained": false
 },
 {
  "id": "sku-matrix",
  "label": "Матрица товаров · XLSX",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.write",
  "href": "/tools/sku-matrix",
  "retained": true
 },
 {
  "id": "import-defects",
  "label": "Дефекты импорта",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "quality.read",
  "href": "/tools/import-defects",
  "retained": true
 },
 {
  "id": "quality-expiry",
  "label": "Сроки документов",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "compliance.read",
  "href": "/tools/quality-expiry",
  "retained": true
 },
 {
  "id": "food-specs",
  "label": "Характеристики товара",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/products/specs",
  "retained": false
 },
 {
  "id": "sku-attributes",
  "label": "Операционные атрибуты товара",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/products/attributes",
  "retained": false
 },
 {
  "id": "core-field-provenance",
  "label": "Источники полей карточки",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/tools/core-field-provenance",
  "retained": true
 },
 {
  "id": "compliance",
  "label": "Документы качества",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "compliance.read",
  "href": "/tools/compliance",
  "retained": true
 },
 {
  "id": "quality",
  "label": "Проверка каталога",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "quality.read",
  "href": "/tools/quality",
  "retained": true
 },
 {
  "id": "catalog-quality",
  "label": "История качества справочника",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "quality.read",
  "href": "/tools/catalog-quality",
  "retained": true
 },
 {
  "id": "catalog-extended-export",
  "label": "Расширенная выгрузка · XLSX",
  "space": "products",
  "spaceLabel": "Товары",
  "root": "/products",
  "permission": "catalog.read",
  "href": "/tools/catalog-extended-export",
  "retained": true
 },
 {
  "id": "sku-launch",
  "label": "Запуск товара из идеи",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "ideas.read",
  "href": "/tools/sku-launch",
  "retained": true
 },
 {
  "id": "samples",
  "label": "Образцы товаров",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "samples.read",
  "href": "/products/samples",
  "retained": false
 },
 {
  "id": "content-experiments",
  "label": "Сравнение карточек",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "content.read",
  "href": "/tools/content-experiments",
  "retained": true
 },
 {
  "id": "packaging",
  "label": "Макеты упаковки",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "design.read",
  "href": "/tools/packaging",
  "retained": true
 },
 {
  "id": "content-quality",
  "label": "Качество карточек",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "content.read",
  "href": "/tools/content-quality",
  "retained": true
 },
 {
  "id": "new-products",
  "label": "Новые продукты · ИИ-упаковка",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "design.read",
  "href": "/products/design",
  "retained": false
 },
 {
  "id": "designer",
  "label": "Студия дизайнера",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "design.read",
  "href": "/products/designer",
  "retained": false
 },
 {
  "id": "content",
  "label": "Контент",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "content.read",
  "href": "/products/content",
  "retained": false
 },
 {
  "id": "ideas",
  "label": "Идеи",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "ideas.read",
  "href": "/products/ideas",
  "retained": false
 },
 {
  "id": "radar",
  "label": "Радар идей",
  "space": "new-products",
  "spaceLabel": "Новые продукты",
  "root": "/products/new",
  "permission": "ideas.read",
  "href": "/tools/radar",
  "retained": true
 },
 {
  "id": "marketplace-sales",
  "label": "Отчёт WB / Ozon",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "marketplace_reports.read",
  "href": "/sales/report",
  "retained": false
 },
 {
  "id": "buyer-conversations",
  "label": "Вопросы и диалоги покупателей",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "reviews.read",
  "href": "/tools/buyer-conversations",
  "retained": true
 },
 {
  "id": "price-economics",
  "label": "Экономика цены",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "finance.read",
  "href": "/tools/price-economics",
  "retained": true
 },
 {
  "id": "change-reviews",
  "label": "Проверка цен и рекламы",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "sales.read",
  "href": "/tools/change-reviews",
  "retained": true
 },
 {
  "id": "review-analysis",
  "label": "Темы отзывов",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "reviews.read",
  "href": "/tools/review-analysis",
  "retained": true
 },
 {
  "id": "data-marts",
  "label": "Аналитические срезы",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "catalog.read",
  "href": "/tools/data-marts",
  "retained": true
 },
 {
  "id": "sales-signals",
  "label": "Сигналы продаж",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "sales.read",
  "href": "/sales/signals",
  "retained": false
 },
 {
  "id": "sales",
  "label": "Продажи",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "sales.read",
  "href": "/tools/sales",
  "retained": true
 },
 {
  "id": "crm",
  "label": "CRM",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "crm.read",
  "href": "/sales/clients",
  "retained": false
 },
 {
  "id": "reviews",
  "label": "Покупатели",
  "space": "sales",
  "spaceLabel": "Продажи",
  "root": "/sales",
  "permission": "reviews.read",
  "href": "/sales/reviews",
  "retained": false
 },
 {
  "id": "marketplace-stocks",
  "label": "Остатки по складам",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "catalog.read",
  "href": "/supply/stock",
  "retained": false
 },
 {
  "id": "shipment-plans",
  "label": "Планы отгрузок и приёмка",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/supply/shipments",
  "retained": false
 },
 {
  "id": "supplier-sku-conditions",
  "label": "Условия поставщиков по товарам",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "catalog.read",
  "href": "/tools/supplier-sku-conditions",
  "retained": true
 },
 {
  "id": "rfqs",
  "label": "Запросы КП",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "suppliers.read",
  "href": "/supply/rfq",
  "retained": false
 },
 {
  "id": "suppliers",
  "label": "Поставщики",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "suppliers.read",
  "href": "/supply/suppliers",
  "retained": false
 },
 {
  "id": "contracts",
  "label": "Договоры поставщиков",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "suppliers.read",
  "href": "/supply/contracts",
  "retained": false
 },
 {
  "id": "procurement",
  "label": "Закупки и приёмка",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/supply/orders",
  "retained": false
 },
 {
  "id": "supply-risk",
  "label": "Риск задержки поставки",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/supply-risk",
  "retained": true
 },
 {
  "id": "disposal",
  "label": "Списание партий",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/disposal",
  "retained": true
 },
 {
  "id": "quarantine",
  "label": "Карантин партий",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/quarantine",
  "retained": true
 },
 {
  "id": "forecast-decisions",
  "label": "Решения по прогнозам",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/forecast-decisions",
  "retained": true
 },
 {
  "id": "forecast-quality",
  "label": "Качество прогноза",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/forecast-quality",
  "retained": true
 },
 {
  "id": "forecast-automation",
  "label": "Расписание проверки прогноза",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/tools/forecast-automation",
  "retained": true
 },
 {
  "id": "planning",
  "label": "Планирование закупок",
  "space": "supply",
  "spaceLabel": "Закупки и склад",
  "root": "/supply",
  "permission": "procurement.read",
  "href": "/supply",
  "retained": false
 },
 {
  "id": "management-profit",
  "label": "Управленческая прибыль",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/finance",
  "retained": false
 },
 {
  "id": "finance-mapping",
  "label": "Сопоставление статей",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/tools/finance-mapping",
  "retained": true
 },
 {
  "id": "order-payments",
  "label": "Планы оплаты заказов",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "procurement.read",
  "href": "/tools/order-payments",
  "retained": true
 },
 {
  "id": "payout-reconciliation",
  "label": "Сверка выплат и поступлений",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/finance/payouts/register",
  "retained": false
 },
 {
  "id": "finance",
  "label": "Финансы",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/tools/finance",
  "retained": true
 },
 {
  "id": "lot-costs",
  "label": "Себестоимость партий",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/finance/lot-costs",
  "retained": false
 },
 {
  "id": "lot-allocations",
  "label": "Распределение затрат",
  "space": "finance",
  "spaceLabel": "Финансы",
  "root": "/finance",
  "permission": "finance.read",
  "href": "/tools/lot-allocations",
  "retained": true
 },
 {
  "id": "automatic-capture",
  "label": "Автоматические отчёты",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/tools/automatic-capture",
  "retained": true
 },
 {
  "id": "process-maps",
  "label": "Карты процессов",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/team/processes",
  "retained": false
 },
 {
  "id": "process-uat",
  "label": "Ролевые проверки процессов",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/tools/process-uat",
  "retained": true
 },
 {
  "id": "team",
  "label": "Команда",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "team.read",
  "href": "/team/people",
  "retained": false
 },
 {
  "id": "workload",
  "label": "Нагрузка и сроки",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/team/workload",
  "retained": false
 },
 {
  "id": "effort",
  "label": "Замеры трудозатрат",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/tools/effort",
  "retained": true
 },
 {
  "id": "monthly-adoption",
  "label": "Месячное внедрение",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/tools/monthly-adoption",
  "retained": true
 },
 {
  "id": "knowledge",
  "label": "База знаний",
  "space": "team",
  "spaceLabel": "Команда",
  "root": "/team",
  "permission": "tasks.read",
  "href": "/tools/knowledge",
  "retained": true
 },
 {
  "id": "marketplace-sources",
  "label": "Источники маркетплейсов",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "integrations.read",
  "href": "/tools/marketplace-sources",
  "retained": true
 },
 {
  "id": "pii-lifecycle",
  "label": "Хранение персональных данных",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "reviews.read",
  "href": "/tools/pii-lifecycle",
  "retained": true
 },
 {
  "id": "access-policies",
  "label": "Политики доступа",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "team.write",
  "href": "/settings/access",
  "retained": false
 },
 {
  "id": "notification-settings",
  "label": "Настройки уведомлений",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "notifications.read",
  "href": "/settings/notifications",
  "retained": false
 },
 {
  "id": "automation",
  "label": "Автоматизация",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "automation.write",
  "href": "/tools/automation",
  "retained": true
 },
 {
  "id": "request-metrics",
  "label": "Проверка подключений",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "audit.read",
  "href": "/tools/request-metrics",
  "retained": true
 },
 {
  "id": "queue-health",
  "label": "Очередь обработки",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "audit.read",
  "href": "/tools/queue-health",
  "retained": true
 },
 {
  "id": "retention",
  "label": "Хранение истории",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "audit.read",
  "href": "/tools/retention",
  "retained": true
 },
 {
  "id": "assistant-tools",
  "label": "Инструменты помощника",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "tasks.read",
  "href": "/tools/assistant-tools",
  "retained": true
 },
 {
  "id": "ai-gateway",
  "label": "Расходы на ИИ",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "notifications.read",
  "href": "/tools/ai-gateway",
  "retained": true
 },
 {
  "id": "prompts",
  "label": "Промпты и проверки",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "tasks.read",
  "href": "/tools/prompts",
  "retained": true
 },
 {
  "id": "onboarding",
  "label": "Готовность организации",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "team.read",
  "href": "/tools/onboarding",
  "retained": true
 },
 {
  "id": "sessions",
  "label": "Активные сессии",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "tasks.read",
  "href": "/settings/sessions",
  "retained": false
 },
 {
  "id": "streams",
  "label": "Потоки данных",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "integrations.read",
  "href": "/tools/streams",
  "retained": true
 },
 {
  "id": "integrations",
  "label": "Интеграции",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "integrations.read",
  "href": "/settings/integrations",
  "retained": false
 },
 {
  "id": "audit",
  "label": "Журнал действий",
  "space": "settings",
  "spaceLabel": "Настройки",
  "root": "/settings",
  "permission": "audit.read",
  "href": "/settings/audit",
  "retained": false
 }
];
/** Keep the 86 original entry points for bookmarks; only 49 real tools belong in the catalog. */
export const serviceTools=retainedTools.filter(tool=>tool.retained);
export function toolByPath(path:string){const id=path.split('?')[0].match(/^\/tools\/([^/]+)$/)?.[1];return retainedTools.find(tool=>tool.id===id||(tool.id==='designer'&&path.split('?')[0]==='/products/designer'))}
export function retainedAllowed(tool:RetainedTool,user:Pick<User,'roles'|'permissions'>){
 const can=(permission:string)=>user.permissions.includes(permission);
 if(tool.id==='access-policies')return user.roles.includes('admin')&&can('team.write');
 if(tool.id==='supplier-sku-conditions')return can('catalog.read')&&(can('suppliers.read')||can('procurement.read'));
 if(tool.id==='pii-lifecycle')return can('reviews.read')||can('crm.read');
 if(tool.id==='content-experiments')return can('content.read')||can('sales.read');
 if(tool.id==='order-payments')return can('procurement.read')||can('finance.read');
 return !tool.permission||can(tool.permission);
}
export function toolTarget(id:string){return retainedTools.find(tool=>tool.id===id)?.href??'/'}
