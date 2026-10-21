import type {KnowledgeDocument} from './knowledge';

export type KnowledgeLink={code:string;section:string};
export const knowledgeBlocks=[
 {code:'guide-start',label:'Начало работы',description:'Устройство программы, роли и общие правила'},
 {code:'guide-tasks',label:'Главная и Задачи',description:'Рабочий день, задачи, согласования и контроль'},
 {code:'guide-products',label:'Товары',description:'Каталог, связи с площадками и качество данных'},
 {code:'guide-new-products',label:'Новые продукты',description:'Исследования, идеи, разработки и образцы'},
 {code:'guide-content',label:'Контент и дизайн',description:'Материалы, изображения и оформление товаров'},
 {code:'guide-sales',label:'Продажи',description:'Результаты, цены, отзывы и оптовые клиенты'},
 {code:'guide-supply',label:'Закупки и склад',description:'Пополнение, заказы, отгрузки и остатки'},
 {code:'guide-finance',label:'Финансы',description:'Прибыль, расходы, себестоимость и выплаты'},
 {code:'guide-team',label:'Команда',description:'Сотрудники, нагрузка, процессы и знания'},
 {code:'guide-settings',label:'Настройки',description:'Подключения, доступы и состояние системы'},
];
const definitions:[code:string,sections:Record<string,string[]>][]=[
 ['guide-tasks',{
  home:['/'],tasks:['/tasks'],calendar:['/tasks/calendar'],approvals:['/tasks/approvals'],
  setup:['/tasks/recurring','/tasks/templates','/team/rules'],control:['/operations'],autopilot:['/operations/autopilot'],
 }],
 ['guide-products',{
  catalog:['/products'],fill:['/products/fill'],import:['/products/import'],mapping:['/products/quality'],
  specs:['/products/specs'],attributes:['/products/attributes'],readiness:['/products/readiness'],documents:['/products/documents'],
 }],
 ['guide-new-products',{
  pipeline:['/products/new'],discovery:['/products/discovery'],ideas:['/products/ideas'],development:['/products/development'],samples:['/products/samples'],
 }],
 ['guide-content',{
  purpose:['/content'],materials:['/products/content'], 'cards-ai':['/products/cards'],editor:['/products/editor'],packaging:['/products/design'],designer:['/products/designer'],
 }],
 ['guide-sales',{
  summary:['/sales','/sales/focus','/sales/month','/sales/signals'],
  analytics:['/sales/report','/sales/trends','/sales/channels','/sales/abc','/sales/geo','/sales/funnel'],
  prices:['/sales/prices','/sales/prices/preview','/sales/prices/index','/sales/prices/promos','/sales/price-effect'],ads:['/sales/ads'],
  reviews:['/sales/reviews','/sales/reviews/questions','/sales/reviews/drafts','/sales/reviews/templates','/sales/reviews/insights'],b2b:['/sales/clients','/sales/b2b'],
 }],
 ['guide-supply',{
  planning:['/supply','/supply/ozon','/supply/turnover'],orders:['/supply/orders','/supply/shipments'],
  stock:['/supply/stock','/supply/warehouse','/supply/wb','/supply/stuck','/supply/lots'],suppliers:['/supply/suppliers','/supply/sourcing','/supply/rfq','/supply/contracts'],
 }],
 ['guide-finance',{
  overview:['/finance'],unit:['/finance/unit'],'ozon-fees':['/finance/ozon-fees'],payouts:['/finance/payouts','/finance/payouts/register'],
  'supplier-payments':['/finance/cashflow'],expenses:['/finance/expenses'],costs:['/products/costs','/finance/lot-costs'],
 }],
 ['guide-team',{workload:['/team','/team/workload','/team/time'],people:['/team/people'],processes:['/team/processes'],knowledge:['/team/knowledge']}],
 ['guide-settings',{
  purpose:['/settings'],integrations:['/settings/integrations'],onec:['/settings/onec'],launch:['/settings/launch'],
  rules:['/settings/access','/settings/notifications','/settings/calendar'],automation:['/settings/automation'],control:['/settings/system','/settings/audit','/settings/sessions'],tools:['/settings/tools'],
 }],
];
export const knowledgeLinks:Record<string,KnowledgeLink>=Object.fromEntries(definitions.flatMap(([code,sections])=>Object.entries(sections).flatMap(([section,paths])=>paths.map(path=>[path,{code,section}]))));
export function knowledgeLink(path:string){
 const page=path.split('?')[0];
 return knowledgeLinks[page]??(page.startsWith('/tools/')?{code:'guide-settings',section:'tools'}:undefined);
}
/** Never link an archived document, an inaccessible document or an absent section. */
export function instructionHref(path:string,documents:Pick<KnowledgeDocument,'id'|'code'|'archived'|'readable'|'sections'>[]){
 const link=knowledgeLink(path);if(!link)return;
 const document=documents.find(document=>document.code===link.code&&!document.archived&&document.readable&&document.sections.some(section=>section.key===link.section));
 return document?'/team/knowledge?doc='+encodeURIComponent(document.code)+'#kb-'+link.section:undefined;
}
