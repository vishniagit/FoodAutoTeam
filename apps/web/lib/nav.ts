export type NavItem = {href:string;label:string;permission?:string};
export const sections:NavItem[] = [
  {href:'/products',label:'Товары',permission:'catalog.read'},
  {href:'/sales',label:'Продажи',permission:'marketplace_reports.read'},
  {href:'/supply',label:'Закупки и склад',permission:'procurement.read'},
  {href:'/finance',label:'Финансы',permission:'finance.read'},
  {href:'/team',label:'Команда',permission:'team.read'},
  {href:'/settings',label:'Настройки',permission:'integrations.read'},
];
export const routes:NavItem[] = [
  {href:'/',label:'Мой день',permission:'tasks.read'},{href:'/tasks',label:'Задачи',permission:'tasks.read'},...sections,
  {href:'/products/new',label:'Запуск новинки',permission:'ideas.read'},
  {href:'/products/ideas',label:'Идеи',permission:'ideas.read'},
  {href:'/products/content',label:'Контент',permission:'content.read'},
  {href:'/products/quality',label:'Качество данных',permission:'catalog.read'},
  {href:'/sales/signals',label:'Сигналы продаж',permission:'sales.read'},
  {href:'/sales/prices',label:'Цены',permission:'sales.read'},
  {href:'/sales/prices/index',label:'Индекс цен Ozon',permission:'sales.read'},
  {href:'/sales/reviews',label:'Отзывы',permission:'reviews.read'},
  {href:'/sales/ads',label:'Реклама',permission:'sales.read'},
  {href:'/sales/report',label:'Детальный отчёт',permission:'marketplace_reports.read'},
  {href:'/supply/orders',label:'Заказы поставщикам',permission:'procurement.read'},
  {href:'/supply/stock',label:'Остатки по складам',permission:'catalog.read'},
  {href:'/supply/ozon',label:'Поставки на Ozon',permission:'catalog.read'},
  {href:'/supply/shipments',label:'Поставки',permission:'procurement.read'},
  {href:'/supply/suppliers',label:'Поставщики',permission:'suppliers.read'},
  {href:'/supply/rfq',label:'Запросы КП',permission:'suppliers.read'},
  {href:'/finance/unit',label:'Юнит-экономика',permission:'finance.read'},
  {href:'/finance/payouts',label:'Выплаты',permission:'finance.read'},
  {href:'/finance/expenses',label:'Расходы',permission:'finance.read'},
  {href:'/finance/cashflow',label:'Платежи',permission:'procurement.read'},
  {href:'/team/workload',label:'Нагрузка',permission:'tasks.read'},
  {href:'/team/processes',label:'Процессы',permission:'tasks.read'},
  {href:'/team/knowledge',label:'База знаний',permission:'tasks.read'},
  {href:'/team/people',label:'Сотрудники',permission:'team.read'},
  {href:'/settings/integrations',label:'Подключения',permission:'integrations.read'},
  {href:'/settings/automation',label:'Автоматизация',permission:'automation.write'},
  {href:'/settings/access',label:'Доступы',permission:'team.write'},
  {href:'/settings/notifications',label:'Уведомления',permission:'notifications.read'},
  {href:'/settings/system',label:'Система',permission:'audit.read'},
];
export function routeFor(path:string) {return routes.filter(r=>path===r.href||r.href!=='/'&&path.startsWith(r.href+'/')).sort((a,b)=>b.href.length-a.href.length)[0];}
export function allowed(item:NavItem,permissions:string[]) {return !item.permission||permissions.includes(item.permission);}
export const legacyHref=(page:string)=>'/legacy/'+encodeURIComponent(page);
