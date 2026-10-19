import {supplyGroups} from './supplyGuide';

export type WorkspaceGroup={id:string;label:string;paths:readonly string[]};
export type WorkspaceDefinition={id:string;label:string;groups:WorkspaceGroup[]};
export const workspaceDefinitions:WorkspaceDefinition[]=[
 {id:'home',label:'Моё пространство',groups:[{id:'day',label:'Рабочий день',paths:['/','/operations','/operations/autopilot','/tasks','/tasks/calendar']}]},
 {id:'tasks',label:'Задачи',groups:[{id:'work',label:'Работа с задачами',paths:['/tasks','/operations','/operations/autopilot','/tasks/calendar','/tasks/approvals','/tasks/recurring','/tasks/templates']}]},
 {id:'products',label:'Товары',groups:[
  {id:'catalog',label:'Каталог',paths:['/products','/products/fill','/products/quality','/products/import']},
  {id:'details',label:'Характеристики',paths:['/products/specs','/products/attributes']},
  {id:'quality',label:'Документы и учёт',paths:['/products/documents','/products/costs']},
 ]},
 {id:'new-products',label:'Новые продукты',groups:[
  {id:'research',label:'Исследования',paths:['/products/discovery','/products/development']},
  {id:'development',label:'Разработка и запуск',paths:['/products/new','/products/ideas','/products/samples','/products/readiness']},
  {id:'content',label:'Контент',paths:['/products/content','/products/cards']},
  {id:'design',label:'Дизайн и фото',paths:['/products/design','/products/editor','/products/designer']},
 ]},
 {id:'sales',label:'Продажи',groups:[
  {id:'overview',label:'Сводка',paths:['/sales','/sales/focus','/sales/month']},
  {id:'analytics',label:'Аналитика',paths:['/sales/report','/sales/trends','/sales/channels','/sales/abc','/sales/geo','/sales/funnel','/sales/signals']},
  {id:'pricing',label:'Цены и продвижение',paths:['/sales/prices','/sales/prices/preview','/sales/prices/index','/sales/prices/promos','/sales/price-effect','/sales/ads']},
  {id:'customers',label:'Покупатели',paths:['/sales/reviews','/sales/reviews/drafts','/sales/reviews/questions','/sales/reviews/templates','/sales/reviews/insights','/sales/clients','/sales/b2b']},
 ]},
 {id:'supply',label:'Закупки и склад',groups:supplyGroups.map(group=>({...group}))},
 {id:'finance',label:'Финансы',groups:[
  {id:'results',label:'Результаты',paths:['/finance','/finance/unit','/finance/ozon-fees']},
  {id:'payments',label:'Платежи и выплаты',paths:['/finance/cashflow','/finance/payouts','/finance/payouts/register']},
  {id:'costs',label:'Расходы и себестоимость',paths:['/finance/expenses','/finance/lot-costs']},
 ]},
 {id:'team',label:'Команда',groups:[
  {id:'people',label:'Люди и нагрузка',paths:['/team','/team/people','/team/workload','/team/time']},
  {id:'processes',label:'Процессы и знания',paths:['/team/processes','/team/rules','/team/knowledge']},
 ]},
 {id:'settings',label:'Настройки',groups:[
  {id:'connections',label:'Подключения и запуск',paths:['/settings','/settings/integrations','/settings/onec','/settings/launch']},
  {id:'rules',label:'Команда и правила',paths:['/settings/access','/settings/notifications','/settings/calendar','/settings/automation']},
  {id:'control',label:'Контроль',paths:['/settings/system','/settings/audit','/settings/sessions']},
 ]},
];
