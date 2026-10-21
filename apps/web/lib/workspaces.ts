import {supplyGroups} from './supplyGuide';
import {serviceTools} from './retainedTools';

/** Child pages of one object stay reachable without repeating them in section menus. */
export const workspaceObjects=[
 {href:'/sales/prices',label:'Цены',tabs:[
  {href:'/sales/prices',label:'Цены'},
  {href:'/sales/prices/preview',label:'Изменение цены'},
  {href:'/sales/prices/index',label:'Индекс Ozon'},
  {href:'/sales/prices/promos',label:'Акции WB'},
  {href:'/sales/price-effect',label:'Цена и продажи'},
 ]},
 {href:'/products/content',label:'Карточки',tabs:[
  {href:'/products/content',label:'Материалы'},
  {href:'/products/cards',label:'Создание с ИИ'},
 ]},
 {href:'/sales/reviews',label:'Отзывы и вопросы',tabs:[
  {href:'/sales/reviews',label:'Отзывы'},
  {href:'/sales/reviews/questions',label:'Вопросы покупателей'},
  {href:'/sales/reviews/drafts',label:'Черновики ответов'},
  {href:'/sales/reviews/templates',label:'Шаблоны ответов'},
  {href:'/sales/reviews/insights',label:'Аналитика отзывов'},
 ]},
];

export type WorkspaceGroup={id:string;label:string;paths:readonly string[]};
export type WorkspaceDefinition={id:string;label:string;groups:WorkspaceGroup[]};
export const workspaceDefinitions:WorkspaceDefinition[]=[
 {id:'home',label:'Главная',groups:[{id:'day',label:'Рабочий день',paths:['/']}]},
 {id:'tasks',label:'Задачи',groups:[
  {id:'work',label:'Работа',paths:['/tasks?scope=mine','/tasks?scope=team','/tasks/calendar','/tasks/approvals']},
  {id:'setup',label:'Настройка задач',paths:['/tasks/recurring','/tasks/templates','/team/rules']},
  {id:'control',label:'Контроль',paths:['/operations','/operations/autopilot']},
 ]},
 {id:'products',label:'Товары',groups:[
  {id:'catalog',label:'Каталог',paths:['/products','/products/fill','/products/import']},
  {id:'details',label:'Связи и свойства',paths:['/products/quality','/products/specs','/products/attributes']},
  {id:'quality',label:'Качество',paths:['/products/readiness','/products/documents']},
 ]},
 {id:'new-products',label:'Новые продукты',groups:[
  {id:'research',label:'Поиск',paths:['/products/discovery','/products/ideas']},
  {id:'development',label:'Разработка',paths:['/products/new','/products/development','/products/samples']},
 ]},
 {id:'content',label:'Контент и дизайн',groups:[
  {id:'content',label:'Контент и дизайн',paths:['/products/content','/products/editor','/products/design','/products/designer']},
 ]},
 {id:'sales',label:'Продажи',groups:[
  {id:'overview',label:'Сводка',paths:['/sales','/sales/focus','/sales/month','/sales/signals']},
  {id:'analytics',label:'Аналитика',paths:['/sales/report','/sales/trends','/sales/channels','/sales/abc','/sales/geo','/sales/funnel']},
  {id:'pricing',label:'Цены и реклама',paths:['/sales/prices','/sales/ads']},
  {id:'customers',label:'Покупатели',paths:['/sales/reviews']},
  {id:'wholesale',label:'Оптовые клиенты',paths:['/sales/clients','/sales/b2b']},
 ]},
 {id:'supply',label:'Закупки и склад',groups:supplyGroups.map(group=>({...group}))},
 {id:'finance',label:'Финансы',groups:[
  {id:'results',label:'Результаты',paths:['/finance','/finance/unit','/finance/ozon-fees']},
  {id:'payments',label:'Деньги',paths:['/finance/payouts','/finance/payouts/register','/finance/cashflow']},
  {id:'costs',label:'Расходы и себестоимость',paths:['/finance/expenses','/products/costs','/finance/lot-costs']},
 ]},
 {id:'team',label:'Команда',groups:[
  {id:'people',label:'Люди',paths:['/team','/team/people','/team/workload','/team/time']},
  {id:'processes',label:'Процессы и знания',paths:['/team/processes','/team/knowledge']},
 ]},
 {id:'settings',label:'Настройки',groups:[
  {id:'connections',label:'Подключения',paths:['/settings','/settings/integrations','/settings/onec','/settings/launch']},
  {id:'rules',label:'Правила',paths:['/settings/access','/settings/notifications','/settings/calendar','/settings/automation']},
  {id:'control',label:'Контроль',paths:['/settings/system','/settings/audit','/settings/sessions']},
  {id:'tools',label:'Служебные инструменты',paths:['/settings/tools',...serviceTools.map(tool=>tool.href)]},
 ]},
];
