/** Explanations verified against local API services. Never infer completeness from a value. */
export type BlockDescription = {
  id: string;
  title: string;
  what: string;
  how: string;
  sources: { title: string; href: string }[];
  refresh: string;
  code: string[];
  href?: string;
  drill?: string;
};
const source = (title: string, href: string) => ({ title, href });
const sync = source("Синхронизации площадок", "/settings?tab=integrations");
const families = {
  home: [
    "Мой день",
    "Рабочая сводка по вашей роли: задачи, продажи и вопросы, требующие внимания.",
    "Сводка собирается из доступных пользователю задач, оперативных продаж и сигналов. Показатели продаж берутся за выбранное сервером окно, график — за 60 дней; P&L — за предыдущий месяц.",
    [sync, source("Задачи", "/tasks")],
    ["platform_myday.py"],
  ],
  sales: [
    "Продажи",
    "Продажи выбранных товаров и площадок за указанный период.",
    "Показатели суммируются из сохранённых фактов по дням, товарам и площадкам. Финансовая выручка — начисления минус возвраты; оперативная выручка берётся из потока продаж. Проценты считаются от итоговых сумм, неполные данные сопровождаются причиной.",
    [sync, source("Отчёты", "/reports")],
    ["platform_sales.py", "reports_v3.py", "money_v2.py"],
  ],
  products: [
    "Товары",
    "Данные товара, карточек, продаж и остатков в доступном каталоге.",
    "Каталог объединяет SKU с сопоставленными офферами. Продажи берутся из фактов отчётов, остатки — из загруженных снимков с учётом упаковки. Неизвестные или устаревшие значения получают причину отсутствия данных.",
    [source("Каталог", "/products"), sync],
    ["platform_products.py"],
  ],
  supply: [
    "Закупки и склад",
    "Остатки, обеспеченность запасом и потребность в пополнении.",
    "Дни запаса — доступный остаток, делённый на скорость продаж за последние 28 полных дней. При неподтверждённой упаковке, устаревшем снимке или неизвестной скорости срок не рассчитывается. План пополнения учитывает резерв и поступления.",
    [source("Остатки", "/supply?tab=stock"), sync],
    ["stock_v2.py", "replenishment.py", "platform_procurement.py"],
  ],
  finance: [
    "Финансы / P&L",
    "Доходы, расходы и финансовый результат за месяц начисления.",
    "Чистая выручка — продажи минус возвраты. Из неё вычитаются себестоимость, расходы площадок и компании; компенсации учитываются со своим знаком. Реклама берётся из выбранного источника без повторного включения, ручные суммы — из подтверждённых документов.",
    [
      source("Журнал расходов", "/finance?tab=expenses"),
      source("Себестоимость", "/finance?tab=costs"),
      sync,
    ],
    ["pnl_sources.py", "platform_finance.py", "money_v2.py"],
  ],
  insights: [
    "Подсказки",
    "Изменения показателей и сигналы для проверки причин.",
    "Сравниваются выбранный период и база сравнения по сохранённым фактам. Изменение выручки раскладывается на цену, наличие и спрос; при нехватке истории вклад не вычисляется. Связь сигналов сама по себе не доказывает причину.",
    [source("Продажи", "/sales"), sync],
    ["insights_v3.py", "insight_analyses.py"],
  ],
  reports: [
    "Отчёты",
    "Сохранённый отчёт или виджет по выбранным метрикам и измерениям.",
    "Системные метрики агрегируются из фактов SKU × день × площадка, пользовательские — из доступных строк ИИ-таблицы. ДРР — реклама / выручка × 100, маржа — валовая прибыль / выручка × 100. Полнота зависит от всех исходных метрик и покрытия периода.",
    [source("Источники таблиц", "/tables"), sync],
    ["reports_v3.py", "reports_v3_dashboards.py"],
  ],
  tables: [
    "ИИ-таблицы",
    "Пользовательские и системные таблицы с формулами и ИИ-колонками.",
    "Системные строки читаются из ядра платформы, пользовательские — из сохранённых ячеек. Формулы и ссылки вычисляются по настройкам колонок, ИИ-ячейки — по промпту и входам запуска. Отсутствующий результат не заменяется нулём.",
    [source("ИИ-таблицы", "/tables")],
    ["ai_tables.py"],
  ],
  team: [
    "Команда",
    "Сотрудники, доступные задачи и загрузка команды.",
    "Открытые задачи исключают завершённые и отменённые. Просрочка определяется по сроку задачи, недельная загрузка — по неделе срока в московском времени. Учитываются только задачи, доступные текущему пользователю.",
    [source("Состав команды", "/team?tab=people"), source("Задачи", "/tasks")],
    ["platform_team.py"],
  ],
  feedback: [
    "Отзывы и вопросы",
    "Загруженные обращения покупателей и состояние ответов.",
    "Лента объединяет сохранённые отзывы и вопросы площадок с фильтрами экрана. Черновик ответа и опубликованный ответ имеют разные статусы. Чтение ленты не запускает отправку ответа или ИИ-задачу.",
    [source("Лента обращений", "/feedback"), sync],
    ["platform_feedback.py", "review_insights_v2.py"],
  ],
  settings: [
    "Настройки",
    "Параметры работы организации.",
    "Состав, кворум и скоринговая карта комитета сохраняются как версия политики.",
    [source("Настройки комитета", "/settings?tab=assortment-committee")],
    ["committee_common.py"],
  ],
  "new-products": [
    "Новые продукты",
    "Исследования и этапы запуска новых продуктов.",
    "Реестр группируется по сохранённым этапам воронки и состояниям исследования. Счётчики относятся к доступным записям; финансовый прогноз не подменяет фактические продажи.",
    [source("Воронка", "/new-products")],
    ["platform_new_products.py"],
  ],
} as const;
export type BlockFamily = keyof typeof families;
export const blockCatalog: Record<string, BlockDescription> = {};
for (const [id, [title, what, how, sources, code]] of Object.entries(
  families,
)) {
  for (const kind of ["card", "kpi", "chart", "table"]) {
    blockCatalog[`${id}.${kind}`] = {
      id: `${id}.${kind}`,
      title,
      what,
      how,
      sources: [...sources],
      code: [...code],
      refresh:
        id === "team" || id === "tables" || id === "new-products"
          ? "После сохранения изменений и повторного чтения экрана."
          : "После успешной синхронизации и обновления сохранённого расчёта. Фиксированный интервал не гарантируется; время последней загрузки указано в синхронизациях.",
    };
  }
}
const screens: Record<BlockFamily, string[]> = {
  home: [
    "ask",
    "ai-summary",
    "anomalies",
    "analyses",
    "changes",
    "committee-events",
    "new-products",
    "summary",
    "tasks",
    "approvals",
    "decisions",
    "trend",
    "movers",
    "providers",
    "pnl",
    "content",
    "attention",
    "urgent-replenishment",
    "marketing-week",
    "lost-revenue",
  ],
  sales: ["summary-0", "summary-1", "trend", "providers", "movers", "daily"],
  finance: ["summary", "trend", "registry", "totals", "scenarios", "market-operations"],
  supply: ["summary", "chart", "registry", "warehouse", "orders"],
  team: ["summary", "people"],
  "new-products": ["summary", "table", "registry", "committee-new", "committee-upcoming", "committee-queue",
    "committee-intake", "committee-past", "committee-agenda", "committee-members", "committee-controls",
    "committee-protocol-link", "committee-ballot", "committee-decision", "committee-finalize",
    "committee-item-actions", "committee-market", "committee-economics", "committee-forecast", "committee-risks",
    "committee-cannibalization", "committee-packaging", "committee-suppliers", "committee-score", "committee-votes",
    "committee-to-vote", "committee-approval", "committee-protocol-decisions",
    "launch-milestones", "launch-budget", "launch-reviews"],
  reports: ["widget", "urgent-replenishment"],
  products: [],
  insights: [],
  tables: [],
  feedback: [],
  settings: [],
};
// L12: named layout slots supplement the original C11 declarations.
const layoutSlots: Partial<Record<BlockFamily, string[]>> = {
  settings: ["committee-roster", "committee-quorum", "committee-thresholds", "committee-weights", "committee-schedule"],
  sales: [
    "details",
    "details-1",
    "details-2",
    "registry",
    "summary",
    "channels",
  ],
  finance: [
    "channels",
    "content",
    "details",
    "details-1",
    "details-2",
    "details-3",
    "registry",
    "registry-1",
    "summary",
  ],
  products: [
    "details",
    "details-1",
    "details-2",
    "details-3",
    "details-4",
    "details-5",
    "details-6",
    "details-7",
    "registry",
    "signals",
    "summary",
  ],
  supply: ["details", "details-1"],
  feedback: [
    "details",
    "details-1",
    "details-2",
    "details-3",
    "registry",
    "summary",
  ],
  insights: [
    "details",
    "registry",
    "registry-1",
    "signals",
    "signals-1",
    "summary",
  ],
  team: ["details", "details-1"],
  "new-products": ["content", "details", "details-1", "details-2", "details-3"],
  reports: ["registry", "chart", "registry", "summary"],
};
for (const [family, ids] of Object.entries(layoutSlots))
  screens[family as BlockFamily].push(...ids);
screens.sales.push("seasonality", "buyouts", "top", "returns");
screens.supply.push("forecast");
for (const [family, ids] of Object.entries(screens))
  for (const id of ids) {
    blockCatalog[`${family}.${id}`] = {
      ...blockCatalog[`${family}.card`],
      id: `${family}.${id}`,
    };
  }
function explain(
  id: string,
  title: string,
  what: string,
  how: string,
  href?: string,
) {
  blockCatalog[id] = { ...blockCatalog[id], title, what, how, href };
}
const priceFloors: Omit<BlockDescription, "id"> = {
  title: "Минимумы цен",
  what: "Нижняя граница цены товара на каждой площадке.",
  how: "Действует больший из общего минимума товара и настройки площадки. При заполнении из маржи используются сохранённые ставки и себестоимость SKU. Результат округляется вверх до копейки.",
  sources: [source("Товары", "/products"), source("Цены и акции", "/sales?tab=prices&priceTab=floors")],
  refresh: "После сохранения",
  code: ["marketplace_price_rules.py", "mp_action_safety.py"],
};
for (const family of ["sales", "products"]) {
  const id = `${family}.price-floors`;
  blockCatalog[id] = { id, ...priceFloors };
}
blockCatalog["sales.promo-calendar"] = {
  id: "sales.promo-calendar",
  title: "Акции",
  what: "Сохранённые цены акции, участие и маржа по SKU.",
  how: "Из цены продавца вычитаются зарегистрированная себестоимость, логистика, комиссия и реклама. Маржа делит остаток на цену продавца. Без цены SKU или сохранённых ставок расчёта нет.",
  sources: [sync],
  refresh: "После обновления локального календаря и ставок",
  code: ["marketplace_promo_rules.py", "price_economics.py"],
};

// Promotion and seller SEO read the completed marketplace captures.
const adsSearchSource = source("Синхронизации площадок", "/settings?tab=synchronizations");
const seoHref = "/insights?tab=seo";
const campaignHref = "/sales?tab=ads&marketing=campaigns";
for (const [id, title, what, how, href] of [
  ["sales.campaign-detail", "Кампании площадок", "Расход и результаты рекламы по кампаниям, товарам и кластерам.",
    "У WB статистика зон и кластеров показывает два среза расхода кампании. У Ozon расход и продажи поступают из Performance API.", campaignHref],
  ["insights.search-clusters", "Поисковые кластеры наших карточек", "Показы и результаты рекламы WB по кластеру, SKU и кампании.",
    "Данные берутся из дневной статистики кластеров и реестра статусов WB.", seoHref],
  ["insights.seo-dynamics", "Позиции по дням", "Средняя позиция показа и заказы за день по выбранному кластеру.",
    "Дневные значения передаёт WB в рекламной статистике по кластерам.", seoHref],
  ["insights.seo-card", "Проверка карточки", "Слова кластеров с кликами или заказами, которых нет в сохранённой карточке WB.",
    "Слова кластера сравниваются с названием и описанием карточки после нормализации регистра и русских окончаний.", seoHref],
  ["insights.seo-zones", "Поиск и рекомендации", "Доли показов и заказов SKU по зонам WB.",
    "Доля рассчитывается от суммы показов или заказов по загруженным зонам за выбранный период.", seoHref],
]) {
  blockCatalog[id] = {
    id, title, what, how, href,
    sources: [adsSearchSource], refresh: "После успешной синхронизации площадки", code: ["ads_search.py"],
  };
}
// H18: «Отчёт WB/Ozon» charts.
explain(
  "sales.top",
  "Топ-10 товаров",
  "Десять товаров с наибольшими продажами за вычетом возвратов за период отчёта.",
  "Строки оперативного отчёта площадок (дата продажи или возврата, до удержаний) суммируются по нашему товару; без связи с товаром строка площадки идёт отдельно. Переключатель выбирает площадку или все сразу.",
);
explain(
  "sales.returns",
  "Возвраты",
  "Доля возвратов по площадкам и товары, которые возвращают чаще всего.",
  "Доля возвратов = возвращено, шт. / продано, шт. × 100 за тот же период по тем же операциям площадки. Рядом — значение периода сравнения, если оно загружено.",
);
// H17: the top blocks of «Мой день» are layout blocks like the rest.
explain(
  "home.ask",
  "Спросить данные",
  "Вопрос к данным платформы обычными словами.",
  "Вопрос превращается в запрос к сохранённым фактам продаж, остатков и финансов в пределах прав пользователя. Ответ показывает использованные метрики и период; без данных ответ не придумывается.",
  "/reports",
);
explain(
  "home.ai-summary",
  "Сводка дня",
  "Короткий пересказ вчерашнего дня по площадкам.",
  "Сводку готовит ИИ по агрегатам продаж за вчера и обычному уровню прошлых недель. Сводка обновляется по кнопке «Обновить»; при недоступном ИИ показывается причина.",
);
explain(
  "home.anomalies",
  "Резкие скачки и падения",
  "Дни, когда продажи, выручка, остаток или расход товара резко ушли от обычного уровня.",
  "Факт за день сравнивается с обычным уровнем по прошлым неделям. В блоке пять последних отклонений; объяснение «Почему?» готовит ИИ по тем же данным.",
  "/insights?tab=anomalies",
);
explain(
  "home.analyses",
  "Анализы",
  "Заметные результаты готовых анализов: остатки, прогноз, ABC/XYZ и другие.",
  "Каждый анализ считается по сохранённым фактам за 90 дней; неполные данные отмечаются причиной. Карточка открывает полный анализ с формулой.",
  "/insights?tab=analyses",
);
explain(
  "home.changes",
  "Главные изменения",
  "Товары с наибольшим ростом и падением выручки.",
  "Сравниваются текущий и предыдущий периоды по сохранённым фактам. Без полной выручки одного из периодов изменение помечается как неполное.",
  "/insights",
);
explain(
  "home.committee-events",
  "События комитета",
  "Заседания, голосования, решения и задачи запуска.",
  "События комитета показаны за последние две недели. Вехи запуска и сверки видны ответственным и в очереди роли при вакансии.",
  "/new-products?tab=committee",
);
explain(
  "home.new-products",
  "Решения по новым продуктам",
  "Идеи новых продуктов, ожидающие решения.",
  "Число берётся из воронки новых продуктов с учётом прав пользователя.",
  "/new-products",
);
explain(
  "home.lost-revenue",
  "Упущено за 28 дней",
  "Оценка выручки за дни, когда офферы были без остатка.",
  "Для каждого оффера средняя выручка в день с остатком умножается на число наблюдавшихся дней без остатка. При наличии менее семи дней с остатком оценка по офферу пропускается.",
  "/products",
);
blockCatalog["home.lost-revenue"].code = ["lost_revenue.py"];
explain(
  "home.tasks",
  "Мои задачи",
  "Ваши доступные задачи и просрочка.",
  "Список берётся из очереди задач в области «мои», с учётом прав текущего пользователя. Завершённые задачи и сроки обрабатываются сервисом задач.",
  "/tasks?scope=mine",
);
explain(
  "home.approvals",
  "Подтверждения",
  "Решения, ожидающие вашего подтверждения.",
  "Выбираются доступные согласования, по которым пользователь может принять решение. Черновики действий в кабинетах показываются отдельно и сами не выполняются.",
  "/tasks?tab=approvals",
);
explain(
  "home.decisions",
  "Решения",
  "Черновики действий и доступные согласования.",
  "Сервер объединяет черновики mp_actions с согласованиями, по которым разрешено решение текущему пользователю.",
  "/autopilot",
);
explain(
  "home.content",
  "Очередь контента",
  "Карточки с ошибками и предупреждениями качества.",
  "Используется аудит контента: в очередь попадают карточки с ошибками или предупреждениями. Для дизайнера интерфейс показывает вопросы изображений и дизайна.",
  "/products?tab=content",
);
explain(
  "home.pnl",
  "P&L прошлого месяца",
  "Предварительный финансовый результат предыдущего месяца.",
  "Пять групп строятся из тех же строк, которые входят в прибыль до налога. Суммы умножаются на знак строки; полнота группы требует полноты всех её строк.",
  "/finance",
);
explain(
  "sales.movers",
  "Изменения продаж",
  "Товары с изменением продаж относительно базы сравнения.",
  "Для каждого SKU сопоставляются текущий и предыдущий периоды. Без полной выручки одного из периодов изменение не вычисляется.",
  "/sales?tab=trends",
);
explain(
  "supply.orders",
  "Заказы поставщикам",
  "Сохранённые заказы поставщикам и их состояние.",
  "Показываются строки заказов с количествами, сроками и статусами из локального реестра закупок. Оформление заказа не отправляет запрос на маркетплейс.",
);
explain(
  "supply.warehouse",
  "Склад фулфилмента",
  "Последний загруженный снимок складских остатков.",
  "Остатки берутся из локально сохранённых данных 1С и сопоставляются с товарами. Отсутствующий или устаревший снимок сопровождается причиной; это не подтверждение фактического наличия сегодня.",
);
explain(
  "finance.scenarios",
  "Сохранённые сценарии",
  "Расчёт прибыли по сохранённой версии сценария и офферу.",
  "Прибыль складывается из выручки за вычетом себестоимости и расходов за каждый день. Версия хранит использованные допущения и данные.",
  "/finance?tab=unit",
);
explain(
  "finance.totals",
  "Итоги P&L",
  "Финансовые итоги месяца и полнота расчёта.",
  "Итоги складываются из включённых строк P&L с их знаками. Неподтверждённые строки сохраняют предварительный итог; полнота и причины берутся из ответа сервера.",
);
explain(
  "reports.widget",
  "Виджет отчёта",
  "Метрики сохранённого виджета за его период и фильтры.",
  blockCatalog["reports.card"].how,
);
explain(
  "reports.urgent-replenishment",
  "Срочно пополнить",
  "Рекомендации WB и Ozon из последних снимков, до пяти товаров.",
  "Отбираются товары с решением срочно закупить и положительным количеством. Список сортируется по дням до нулевого остатка.",
  "/reports?tab=marketplaces&view=replenishment",
);
blockCatalog["home.urgent-replenishment"] = {
  ...blockCatalog["reports.urgent-replenishment"],
  id: "home.urgent-replenishment",
};
blockCatalog["reports.marketplaces.urgent-replenishment"] = {
  ...blockCatalog["reports.urgent-replenishment"],
  id: "reports.marketplaces.urgent-replenishment",
};
blockCatalog["home.marketing-week"] = {
  ...blockCatalog["home.card"],
  id: "home.marketing-week",
  title: "Реклама на этой неделе",
  what: "Запланированные размещения на ближайшие семь дней и вышедшие вчера.",
  how: "Переходы покупателей учитываются по коротким ссылкам размещения.",
  sources: [source("Календарь рекламы", "/sales?tab=ads&marketing=calendar")],
  code: ["marketing.py"],
  refresh: "После сохранения размещения или регистрации перехода.",
};
const marketingBlocks = [
  ["calendar", "calendar", "Календарь рекламы", "Дата выхода берётся из публикации или плана."],
  ["calendar", "budget", "Бюджет месяца", "План берётся из размещений, факт — из журнала расходов по дате оплаты."],
  ["placements", "registry", "Размещения", "Товары, короткие ссылки, клики и привязанные строки журнала."],
  ["creators", "registry", "Блогеры", "Размещения и переходы по каждому блогеру или каналу."],
  ["links", "registry", "Короткие ссылки", "Коды, цели и счётчики переходов."],
  ["links", "chart", "Клики по дням", "Дневные итоги по Москве. Предпросмотры и боты исключены из кликов."],
  ["expenses", "registry", "Расходы рекламы", "Подходящие размещения предложены по имени, дате и близости суммы."],
] as const;
for (const [tab, slot, title, how] of marketingBlocks) {
  const id = `sales.marketing-${tab}.${slot}`;
  const entry = {
    ...blockCatalog["home.marketing-week"], id, title, what: title, how,
    sources: [source("Реклама", `/sales?tab=ads&marketing=${tab}`)],
  };
  blockCatalog[id] = entry;
  blockCatalog[`marketing.${slot}`] ??= entry;
}
export function blockFamily(page: string): BlockFamily | undefined {
  const key = page.replace(/^\//, "").split(/[/?#:]/)[0];
  if (key.startsWith("supply-")) return "supply";
  if (key === "dashboard") return "reports";
  return key in families ? (key as BlockFamily) : undefined;
}
export function catalogBlock(
  page: string,
  id: string,
  title?: string,
  kind = "card",
): BlockDescription | undefined {
  const family = blockFamily(page);
  if (!family) return;
  const entry =
    blockCatalog[`${page.replace(":", ".")}.${id}`] ?? blockCatalog[`${family}.${id}`] ?? blockCatalog[`${family}.${kind}`];
  return { ...entry, title: title || entry.title };
}

/** Layout ids include the tab, while preserving the original C11 default ids. */
export function layoutBlockDescription(
  page: string,
  id: string,
  title?: string,
): BlockDescription | undefined {
  const family = blockFamily(page);
  if (!family) return;
  const base = catalogBlock(page, id, title)!;
  const tab = page.startsWith("supply-")
    ? page.slice(7)
    : page.split(":").slice(1).join(":");
  const defaults: Record<string, string> = {
    sales: "overview",
    finance: "pnl",
    supply: "replenishment",
    team: "people",
    "new-products": "funnel",
  };
  const legacy =
    (!tab || defaults[family] === tab) && blockCatalog[`${family}.${id}`];
  const stableId = legacy
    ? legacy.id
    : `${family}.${page.startsWith("dashboard:") ? `${page}.` : tab ? `${tab}.` : ""}${id}`;
  return {
    ...base,
    id: stableId,
    title: title ?? layoutBlockTitle(id) ?? base.title,
  };
}
export function layoutBlockTitle(id: string) {
  const titles: Record<string, string> = {
    summary: "Показатели",
    "summary-0": "Показатели",
    "summary-1": "Дополнительные показатели",
    trend: "Динамика",
    chart: "График",
    providers: "Площадки",
    movers: "Изменения товаров",
    registry: "Реестр",
    totals: "Итоги",
    people: "Сотрудники",
    warehouse: "Склад фулфилмента",
    signals: "Сигналы",
    content: "Данные раздела",
    details: "Подробности",
    table: "Таблица",
  };
  return titles[id.replace(/-\d+$/, "")] ?? titles[id];
}

/** Shared metric names are resolved separately from their screen container. */
export const metricCatalog = [
  {
    match: /подтвержд.*строк/i,
    id: "confirmed_rows",
    how: "Число строк P&L с complete=true / общее число строк месяца. Это показатель подтверждения оснований, а не доля прибыли.",
    code: "platform_finance.py",
  },
  {
    match: /средн.*оценк|рейтинг/i,
    id: "rating",
    how: "Средняя оценка — сумма оценок загруженных отзывов / число отзывов с оценкой в выбранном окне. Отсутствие загруженных отзывов не заменяется нулём.",
    code: "review_insights_v2.py",
  },
  {
    match: /дн.*запас|дней.*запас/i,
    id: "stock_days",
    how: "Дни запаса — доступный остаток / среднесуточные продажи за последние 28 полных дней. При неизвестной скорости, упаковке или устаревшем снимке срок не рассчитывается.",
    code: "stock_v2.py",
  },
  {
    match: /выручк/i,
    id: "revenue",
    how: "Финансовая выручка — продажи минус возвраты по дате финансовой операции площадки. Источник каждой площадки и полнота периода берутся из финансового расчёта; оценка WB до загрузки полного отчёта остаётся предварительной.",
    code: "money_v2.py",
  },
  {
    match: /^продано|продажи, шт|проданные/i,
    id: "units",
    how: "Суммируются проданные единицы из потока продаж до вычета возвратов. Упаковки и единицы площадок проверяются при нормализации; неизвестное количество не становится нулём.",
    code: "reports_v3.py",
  },
  {
    match: /возврат/i,
    id: "returns",
    how: "Возвращённые единицы и суммы берутся из загруженных операций возврата за выбранный период. В чистой выручке сумма возвратов вычитается из продаж; число возвратов показывается отдельно.",
    code: "money_v2.py",
  },
  {
    match: /себестоим/i,
    id: "cogs",
    how: "Себестоимость проданных единиц минус себестоимость возвратов по действующим версиям стоимости на дату операции. Неподтверждённые цены и пересчёт упаковки отмечаются как неполные исходные данные.",
    code: "pnl_sources.py",
  },

  {
    match: /ДРР/i,
    id: "drr",
    how: "ДРР — сумма рекламы из начислений площадок / сумма финансовой выручки × 100. Без полного знаменателя значение не рассчитывается.",
    code: "reports_v3.py",
  },
  {
    match: /маржа/i,
    id: "margin",
    how: "Маржа — сумма валовой прибыли / сумма финансовой выручки × 100. Проценты отдельных SKU не складываются и не усредняются.",
    code: "reports_v3.py",
  },
  {
    match: /средняя цена/i,
    id: "average_price",
    how: "Средняя цена — (оперативная выручка после возвратов + сумма возвратов) / число проданных единиц. Деление выполняется после суммирования исходных значений.",
    code: "reports_v3.py",
  },
  {
    match: /выкуп/i,
    id: "buyout_rate",
    how: "Без сопоставленной когорты заказов и выкупов показатель не рассчитывается. Отношение продаж к заказам за один период не подставляется вместо выкупа.",
    code: "reports_v3.py",
  },
  {
    match: /заказано|заказы/i,
    id: "orders",
    how: "Уникальные заказы считаются по WB srid и отправлениям Ozon, отменённые исключаются. Число заказанных единиц — отдельная метрика нормализованного потока заказов.",
    code: "reports_v3.py",
  },
] as const;
export function metricBlock(
  base: BlockDescription,
  title: string,
): BlockDescription {
  if (base.id.startsWith("home.") && /выручк/i.test(title))
    return {
      ...base,
      id: `${base.id}.revenue_operational`,
      title,
      what: "Оперативная выручка выбранного периода по загруженным продажам.",
      how: "Оперативные продажи минус возвраты из потока продаж. На «Моём дне» используется revenue_operational, а финансовая выручка по начислениям показывается отдельно в финансах.",
      code: ["platform_myday.py", "reports_v3.py"],
    };
  const metric = metricCatalog.find((metric) => metric.match.test(title));
  return metric
    ? {
        ...base,
        id: `${base.id}.${metric.id}`,
        title,
        what: `${title} за выбранный период.`,
        how: metric.how,
        code: [metric.code],
      }
    : base;
}

const analyses: Record<string, [string, string]> = {
  abc: [
    "ABC/XYZ",
    "ABC группирует товары по накопленной доле выручки. XYZ оценивает вариацию продаж за восемь полных недель: X — до 25 %, Y — до 50 %, остальные — Z. Без истории классификация остаётся неизвестной.",
  ],
  turnover: [
    "Оборачиваемость",
    "Стоимость запаса — текущий остаток × действующая себестоимость. Запас выше выбранного порога дней считается замороженным; сроки определяются по скорости продаж за 28 полных дней. Текущий снимок не выдаётся за исторический остаток.",
  ],
  forecast: [
    "Прогноз",
    "Прогноз выручки — факт с начала месяца + оперативная выручка последних 28 дней / 28 × оставшиеся дни месяца. Окончание запаса оценивается по текущему снимку и скорости продаж. Это оценка по темпу без сезонной поправки.",
  ],
  elasticity: [
    "Эластичность цены",
    "Эластичность — относительное изменение проданных единиц / относительное изменение цены покупателя. Сравниваются полные двухнедельные окна до и после ступени цены; до изменения должно быть не менее пяти продаж. Связь не доказывает влияние цены.",
  ],
  margin: [
    "Маржинальность по каналам",
    "Маржинальная прибыль до рекламы — известная прибыль фактов плюс реклама. Маржа канала — эта сумма / финансовая выручка × 100; неполные каналы исключаются.",
  ],
  ads: [
    "ДРР и ROMI",
    "ДРР рекламы — расход рекламы / выручка, атрибутированная рекламой × 100. ROMI — (рекламная выручка × маржа до рекламы / 100 − расход рекламы) / расход рекламы × 100. Используется атрибуция WB. Обычные продажи не считаются доказательством результата рекламы.",
  ],
  feedback: [
    "Темы отзывов",
    "Темы жалоб определяются по словарю выражений в загруженных отзывах. Отзывы с оценкой до трёх считаются отрицательными; четвёрки учитываются только в отдельных критичных темах. Это группировка текста, а не ИИ-диагноз.",
  ],
  seasonality: [
    "Сезонность",
    "Индекс месяца — продажи месяца / среднее по полным месяцам. Для оценки сезонности нужны 12 полных месяцев, при меньшей истории показывается ограничение.",
  ],
  buyout: [
    "Выкуп и возвраты",
    "Доля возвратов — возвращённые единицы / проданные единицы × 100. Выкуп берётся только из счётчиков воронки за точно совпадающий период; продажи и заказы произвольного периода не образуют когорту.",
  ],
  competition: [
    "Сравнение с конкурентами",
    "Цены сравниваются с медианой сопоставимых наблюдений покупателей не старше 48 часов. Регион и упаковка должны совпадать. Счётчик показывает товары дороже медианы более чем на 10 %.",
  ],
};
export const analysisBlockIds = Object.keys(analyses);
for (const [id, [title, how]] of Object.entries(analyses)) {
  blockCatalog[`insights.${id}`] = {
    ...blockCatalog["insights.card"],
    id: `insights.${id}`,
    title,
    what: `${title}: основание для проверки и рабочего решения.`,
    how,
    code: ["insight_analyses.py"],
  };
}
