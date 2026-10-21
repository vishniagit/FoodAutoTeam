import {workspaceDefinitions,workspaceObjects} from './workspaces';
import {retainedAllowed,toolByPath} from './retainedTools';
export type NavItem = {href:string;label:string;permission?:string;anyPermissions?:string[];redirectTo?:string};
export const sections:NavItem[] = [
  {href:'/products',label:'Товары',permission:'catalog.read'},
  {href:'/products/new',label:'Новые продукты',permission:'ideas.read'},
  {href:'/content',label:'Контент и дизайн',anyPermissions:['content.read','design.read'],redirectTo:'/products/content'},
  {href:'/sales',label:'Продажи',permission:'marketplace_reports.read'},
  {href:'/supply',label:'Закупки и склад',permission:'procurement.read'},
  {href:'/finance',label:'Финансы',permission:'finance.read'},
  {href:'/team',label:'Команда',permission:'team.read'},
  {href:'/settings',label:'Настройки',permission:'integrations.read'},
];
export const routes:NavItem[] = [
  {href:'/',label:'Главная',permission:'tasks.read'},{href:'/tasks',label:'Задачи команды',permission:'tasks.read'},{href:'/tasks?scope=mine',label:'Мои задачи',permission:'tasks.read'},{href:'/tasks?scope=team',label:'Задачи команды',permission:'tasks.read'},{href:'/tasks/calendar',label:'Календарь',permission:'tasks.read'},...sections.map(item=>item.href==='/supply'?{...item,label:'Пополнение'}:item),
  {href:'/products/design',label:'Упаковка',permission:'design.read'},
  {href:'/products/cards',label:'Создание с ИИ',permission:'design.read'},
  {href:'/products/editor',label:'Изображения',permission:'design.read'},
  {href:'/settings/tools',label:'Служебные инструменты'},
  {href:'/products/designer',label:'Студия дизайнера',permission:'design.read'},
  {href:'/products/ideas',label:'Идеи',permission:'ideas.read'},
  {href:'/products/discovery',label:'Исследования и поиск',permission:'ideas.read'},
  {href:'/operations',label:'Контроль отклонений',permission:'tasks.read'},
  {href:'/operations/autopilot',label:'Автопилот',permission:'autopilot.read'},
  {href:'/sales/b2b',label:'Запуски B2B',permission:'crm.read'},
  {href:'/products/development',label:'Досье разработок',permission:'development.read'},
  {href:'/products/samples',label:'Образцы',permission:'samples.read'},
  {href:'/products/content',label:'Материалы',permission:'content.read'},
  {href:'/products/quality',label:'Сопоставление с WB и Ozon',permission:'catalog.read'},
  {href:'/products/readiness',label:'Готовность товаров',permission:'catalog.read'},
  {href:'/products/documents',label:'Документы качества',permission:'compliance.read'},
  {href:'/products/specs',label:'Пищевая информация',permission:'catalog.read'},
  {href:'/products/attributes',label:'Особенности товара',permission:'catalog.read'},
  {href:'/products/import',label:'Загрузка из Excel',permission:'catalog.write'},
  {href:'/products/fill',label:'Заполнение данных',permission:'catalog.read'},
  {href:'/products/costs',label:'Себестоимость товаров',permission:'finance.read'},
  {href:'/sales/signals',label:'Сигналы продаж',permission:'sales.read'},
  {href:'/sales/prices',label:'Цены',permission:'sales.read'},
  {href:'/sales/prices/index',label:'Индекс Ozon',permission:'sales.read'},
  {href:'/sales/prices/preview',label:'Изменение цены',permission:'sales.read'},
  {href:'/sales/prices/promos',label:'Акции WB',permission:'sales.read'},
  {href:'/sales/reviews',label:'Отзывы',permission:'reviews.read'},
  {href:'/sales/reviews/drafts',label:'Черновики ответов',permission:'reviews.read'},
  {href:'/sales/reviews/questions',label:'Вопросы покупателей',permission:'reviews.read'},
  {href:'/sales/reviews/templates',label:'Шаблоны ответов',permission:'reviews.read'},
  {href:'/sales/reviews/insights',label:'Аналитика отзывов',permission:'reviews.read'},
  {href:'/sales/ads',label:'Реклама',permission:'sales.read'},
  {href:'/sales/report',label:'Отчёт о продажах',permission:'marketplace_reports.read'},
  {href:'/sales/focus',label:'Главное за неделю',permission:'sales.read'},
  {href:'/sales/month',label:'Прогноз месяца',permission:'marketplace_reports.read'},
  {href:'/sales/trends',label:'Динамика продаж',permission:'sales.read'},
  {href:'/sales/channels',label:'Сравнение площадок',permission:'sales.read'},
  {href:'/sales/abc',label:'ABC-анализ',permission:'marketplace_reports.read'},
  {href:'/sales/geo',label:'География продаж',permission:'marketplace_reports.read'},
  {href:'/sales/funnel',label:'Воронка WB',permission:'sales.read'},
  {href:'/sales/price-effect',label:'Цена и продажи',permission:'sales.read'},
  {href:'/sales/clients',label:'Клиенты и сделки',permission:'crm.read'},
  {href:'/supply/orders',label:'Заказы поставщикам',permission:'procurement.read'},
  {href:'/supply/stock',label:'Остатки по складам',permission:'catalog.read'},
  {href:'/supply/warehouse',label:'Свой склад (1С)',permission:'catalog.read'},
  {href:'/supply/stuck',label:'Проблемный запас Ozon',permission:'catalog.read'},
  {href:'/supply/wb',label:'Запас на складах WB',permission:'catalog.read'},
  {href:'/supply/turnover',label:'Оборачиваемость запаса',permission:'catalog.read'},
  {href:'/supply/ozon',label:'Распределение Ozon по регионам',permission:'catalog.read'},
  {href:'/supply/shipments',label:'Отгрузки на площадки',permission:'procurement.read'},
  {href:'/supply/suppliers',label:'Поставщики',permission:'suppliers.read'},
  {href:'/supply/rfq',label:'Запросы КП',permission:'suppliers.read'},
  {href:'/supply/sourcing',label:'Кто поставляет',permission:'suppliers.read'},
  {href:'/supply/contracts',label:'Договоры',permission:'suppliers.read'},
  {href:'/supply/lots',label:'Партии и сроки',permission:'procurement.read'},
  {href:'/finance/unit',label:'Юнит-экономика',permission:'finance.read'},
  {href:'/finance/ozon-fees',label:'Удержания Ozon',permission:'finance.read'},
  {href:'/finance/payouts',label:'Выплаты',permission:'finance.read'},
  {href:'/finance/payouts/register',label:'Сверка выплат',permission:'finance.read'},
  {href:'/finance/expenses',label:'Расходы',permission:'finance.read'},
  {href:'/finance/cashflow',label:'Оплаты поставщикам',permission:'procurement.read'},
  {href:'/finance/lot-costs',label:'Себестоимость партий',permission:'finance.read'},
  {href:'/team/workload',label:'Нагрузка',permission:'tasks.read'},
  {href:'/team/time',label:'Время команды',permission:'tasks.read'},
  {href:'/team/rules',label:'Правила задач',permission:'tasks.read'},
  {href:'/team/processes',label:'Процессы',permission:'tasks.read'},
  {href:'/team/knowledge',label:'База знаний',permission:'tasks.read'},
  {href:'/team/people',label:'Сотрудники',permission:'team.read'},
  {href:'/settings/integrations',label:'Подключения',permission:'integrations.read'},
  {href:'/settings/onec',label:'1С: остатки склада',permission:'integrations.read'},
  {href:'/settings/automation',label:'Автоматизация',permission:'automation.write'},
  {href:'/settings/access',label:'Доступы',permission:'team.write'},
  {href:'/settings/notifications',label:'Уведомления',permission:'notifications.read'},
  {href:'/settings/system',label:'Система',permission:'audit.read'},
  {href:'/settings/calendar',label:'Рабочий график',permission:'tasks.read'},
  {href:'/settings/launch',label:'Запуск системы',permission:'team.read'},
  {href:'/settings/audit',label:'Журнал действий',permission:'audit.read'},
  {href:'/settings/sessions',label:'Сессии входа',permission:'tasks.read'},
  {href:'/tasks/approvals',label:'Согласования',permission:'approvals.read'},
  {href:'/tasks/recurring',label:'Повторяющиеся',permission:'tasks.read'},
  {href:'/tasks/templates',label:'Шаблоны',permission:'tasks.read'},
];
/** Query variants are distinct pages; a bare /tasks opens the team queue. */
export function routeFor(href:string) {
 const [path,query='']=href.split('?'),params=new URLSearchParams(query);
 return routes.filter(route=>{
  const [target,search]=route.href.split('?');
  if(search)return path===target&&[...new URLSearchParams(search)].every(([key,value])=>params.get(key)===value);
  return path===target||target!=='/'&&path.startsWith(target+'/');
 }).sort((a,b)=>b.href.length-a.href.length)[0];
}
export function allowed(item:NavItem,permissions:string[]) {return item.anyPermissions?item.anyPermissions.some(permission=>permissions.includes(permission)):!item.permission||permissions.includes(item.permission);}
export const legacyHref=(page:string)=>'/legacy/'+encodeURIComponent(page);

export function workspaceSections(permissions:string[],roles:string[]=[]){
 const entries=[{href:'/tasks?scope=team',label:'Задачи',permission:'tasks.read'},...sections];
 return entries.flatMap(item=>{
  if(item.href!=='/content'&&allowed(item,permissions))return [item];
  const id=item.href==='/products/new'?'new-products':item.href.split('?')[0].slice(1);
  const space=workspaceDefinitions.find(space=>space.id===id);
  const paths=space?.groups.flatMap(group=>group.paths)??[];
  const fallback=paths.map(path=>{
   const route=routes.find(route=>route.href===path);
   if(route&&allowed(route,permissions))return route;
   const tab=workspaceObjects.find(object=>object.href===path)?.tabs.map(tab=>routes.find(route=>route.href===tab.href)).find(route=>route&&allowed(route,permissions));
   if(tab)return tab;
   const tool=toolByPath(path);
   return tool&&retainedAllowed(tool,{roles,permissions})?{href:path,label:tool.label,permission:tool.permission??undefined}:undefined;
  }).find(Boolean);
  return fallback?[{...fallback,label:item.label}]:[];
 });
}
