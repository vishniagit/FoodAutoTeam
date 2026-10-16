export type WorkScenario={id:string;title:string;description:string;steps:readonly string[]};
export const sectionScenarios:Record<string,readonly WorkScenario[]>={
 products:[
  {id:'launch',title:'Подготовить и выпустить товар',description:'От идеи к карточке товара, проверке сведений и внутреннему согласованию контента.',steps:['ideas','radar','sku-launch','catalog','food-specs','compliance','content','content-quality']},
  {id:'creative',title:'Оформить товар',description:'Фото, изображения и упаковка связаны с карточкой товара. Создайте материалы и проверьте варианты оформления.',steps:['catalog','new-products','designer','packaging','content','content-experiments']},
  {id:'product-data',title:'Привести данные в порядок',description:'Импортируйте матрицу, устраните замечания, проверьте источники полей и качество справочника.',steps:['marketplace-offers','sku-matrix','import-defects','sku-attributes','core-field-provenance','quality','catalog-quality','catalog-extended-export','quality-expiry']},
 ],
 supply:[
  {id:'replenish',title:'Пополнить запас и принять поставку',description:'Проверьте потребность, выберите поставщика, оформите заказ и зарегистрируйте поступление.',steps:['marketplace-stocks','planning','forecast-decisions','suppliers','rfqs','procurement','shipment-plans','order-payments','lot-costs']},
  {id:'supplier-check',title:'Подготовить поставщика к работе',description:'Сравните предложения, оцените образцы и условия, проверьте договор перед заказом.',steps:['suppliers','supplier-sku-conditions','rfqs','samples','contracts','procurement']},
  {id:'inventory-control',title:'Контролировать запас и риски',description:'Проверьте задержки, изолируйте проблемные партии и оформите решения по списанию.',steps:['supply-risk','forecast-quality','quarantine','disposal','lot-allocations']},
 ],
 sales:[

  {id:'customer-feedback',title:'Разобрать обратную связь',description:'От вопросов и отзывов покупателей к темам, выводам и новым идеям товара.',steps:['buyer-conversations','reviews','review-analysis','ideas']},
  {id:'marketplace-sales-report',title:'Посмотреть продажи WB и Ozon',description:'Загрузите продажи и возвраты за выбранный период, сравните дни и товары, сохраните отчёт CSV.',steps:['marketplace-sales']},
  {id:'sales-control',title:'Проверить продажи и цену',description:'Изучите ежедневные данные, сигналы отклонений и экономику предполагаемых изменений.',steps:['sales','sales-signals','price-economics','change-reviews']},
 ],
 finance:[
  {id:'economics',title:'Проверить экономику и поступления',description:'Разнесите статьи, прочитайте финансовый отчёт и сверьте выплаты с фактическими поступлениями.',steps:['management-profit','finance-mapping','finance','payout-reconciliation','data-marts']},
  {id:'payment-cost',title:'Спланировать платежи и затраты',description:'Свяжите оплаты заказов с себестоимостью партий и распределением расходов.',steps:['order-payments','lot-costs','lot-allocations','price-economics','finance']},
 ],
 team:[
  {id:'daily-collaboration',title:'Выполнить работу и принять решение',description:'Личная и командная очередь, обсуждения, согласования и история результата.',steps:['tasks','approvals','notifications','personal-delivery','team-digests','notification-settings','task-transitions']},
  {id:'team-delivery',title:'Организовать работу команды',description:'Назначьте роли, проверьте загрузку, определите сроки и оцените фактические трудозатраты.',steps:['workload','effort','monthly-adoption']},

  {id:'team-knowledge',title:'Работать со знаниями',description:'Регламенты и документы команды доступны вместе с инструментами поиска и чтения.',steps:['knowledge','assistant-tools']},
 ],
 system:[
  {id:'process-setup',title:'Настроить повторяющийся процесс',description:'Опишите маршрут, подготовьте шаблоны и автоматизацию, затем проверьте работу в ролях.',steps:['process-maps','task-types','automation','process-uat','automatic-capture','forecast-automation']},
  {id:'legacy-crm',title:'Открыть историю CRM',description:'Прежние клиенты и сделки доступны сотрудникам с соответствующими правами.',steps:['crm']},
  {id:'access-setup',title:'Подготовить рабочее пространство',description:'Проверьте готовность, роли доступа, активные входы и подключение систем.',steps:['team','calendar','marketplace-sources','onboarding','access-policies','sessions','integrations']},
  {id:'service-control',title:'Проверить работу платформы',description:'Проверьте очереди, обработку событий и задержки запросов; изменения доступны в журнале.',steps:['queue-health','streams','request-metrics','audit']},
  {id:'data-ai',title:'Управлять данными и AI',description:'Настройки хранения, персональных данных, протокола AI и шаблонов запросов.',steps:['pii-lifecycle','retention','ai-gateway','prompts']},
 ],
};
export const stepDescriptions:Record<string,string>={
 'marketplace-sales':'Продажи и возвраты WB и Ozon по дням и товарам, загрузка из API и CSV',ideas:'Собрать идеи и принять решение о развитии товара',radar:'Сравнить идеи по заданным критериям','sku-launch':'Создать товар из выбранной идеи',catalog:'Карточки товаров, цены и зарегистрированные остатки','food-specs':'Состав, характеристики и фактические сведения',compliance:'Документы качества и подтверждающие материалы',content:'Тексты и карточки для внутреннего согласования','content-quality':'Проверка атрибутов и замечаний модерации','new-products':'Новый дизайн упаковки по товару и референсам с помощью ИИ',designer:'Создание изображения из фото, шаблона и текста',packaging:'Макеты упаковки и версии оформления','content-experiments':'Сравнение вариантов по наблюдениям команды',planning:'Оценка спроса и рекомендации пополнения','forecast-decisions':'Проверка сохранённого расчёта и решение закупщика',suppliers:'Контакты и этапы работы с поставщиками',rfqs:'Техническое задание и история запросов предложения',procurement:'Заказы, партийные остатки и операции склада','shipment-plans':'Планирование отгрузки и подтверждение приёмки','order-payments':'Планы оплаты и связь с заказами','lot-costs':'Затраты и расчёт себестоимости партии','lot-allocations':'Распределение расходов по партиям',samples:'Запрос, получение и оценка образца',contracts:'Условия и внутреннее согласование договора',crm:'Клиенты, сделки, история и следующий контакт',sales:'Ежедневные показатели продаж, цены и запас',reviews:'Отзывы и черновики ответов','buyer-conversations':'Вопросы покупателей и история диалога','review-analysis':'Темы отзывов, цитаты и идеи','price-economics':'Себестоимость и минимальная маржа','finance-mapping':'Сопоставление статей финансовых операций',finance:'Финансовые отчёты и платёжный календарь','payout-reconciliation':'Проверка выплат и поступлений',team:'Сотрудники, роли и доступная команда',workload:'Нагрузка, сроки и просрочки исполнителей',calendar:'Рабочие часы и исключения','process-maps':'Маршруты и распределение ролей','task-types':'Сроки и чек-листы типовых задач',automation:'Правила автоматического создания действий'};
