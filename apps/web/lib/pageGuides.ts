import {toolByPath} from './retainedTools';
import {workspaceObject,workspaceRoute} from './workspaceNavigation';
import {allowed,routeFor,sections} from './nav';

import {pageRegistry,workspaceRoot,type PageGuide as Guide} from './navigation/registry';
export const pageGuides:Record<string,Guide>=Object.fromEntries(pageRegistry.map(page=>[page.href,{title:page.label,...page.guide}]));
const productGuides:Record<string,Guide>={
 '':{title:'Карточка товара',purpose:'Вся информация о товаре и следующий шаг по работе с ним.',steps:['Проверьте основные показатели','Выберите нужную вкладку','Откройте данные или связанную задачу']},
 sales:{title:'Продажи товара',purpose:'Динамика продаж выбранного товара.',steps:['Проверьте период и площадки','Сравните текущие и предыдущие продажи','Посмотрите связанные отклонения']},
 stock:{title:'Остатки товара',purpose:'Запас, скорость продаж и распределение по складам.',steps:['Проверьте доступный запас','Посмотрите дефицит по регионам','Перейдите к закупке или поставке']},
 economics:{title:'Экономика товара',purpose:'Цена, себестоимость и прибыль на единицу.',steps:['Проверьте себестоимость','Сравните выплаты по площадкам','Оцените маржу и условия продажи']},
 supply:{title:'Закупки товара',purpose:'Заказы, поставщики и пополнение выбранного товара.',steps:['Проверьте историю закупок','Оцените ближайшие поставки','Откройте нужный заказ']},
 data:{title:'Данные товара',purpose:'Основные поля, состав и характеристики товара.',steps:['Проверьте недостающие поля','Уточните сведения о товаре','Сохраните и проверьте карточку']},
 channels:{title:'Связи с площадками',purpose:'Соответствие товара предложениям WB и Ozon.',steps:['Проверьте связанные предложения','Сверьте артикулы и количество в наборе','Исправьте связь при необходимости']},
 content:{title:'Контент товара',purpose:'Описание, изображения и заполненность карточек.',steps:['Выберите площадку','Посмотрите замечания к контенту','Проверьте подготовленные исправления']},
 documents:{title:'Документы товара',purpose:'Материалы качества и приёмки.',steps:['Выберите документ','Проверьте источник и актуальность','Откройте подтверждающие материалы']},
 history:{title:'История товара',purpose:'Изменения карточки и связанные события.',steps:['Найдите нужное событие','Посмотрите автора и содержание','Сверьте изменение с текущей карточкой']},
};
export function getPageGuide(href:string):Guide{
 const path=href.split('?')[0];
 if(path==='/tasks')return {...pageGuides['/tasks'],title:routeFor(href)?.label??pageGuides['/tasks'].title};
 if(path.startsWith('/tools/')){const tool=toolByPath(path);return {title:(tool&&!tool.retained?routeFor(tool.href)?.label:tool?.label)??'Инструмент приложения',purpose:'Дополнительные операции рабочего пространства. Область данных и доступные действия показаны внутри инструмента.',steps:['Выберите нужную запись или объект внутри инструмента','Проверьте источник, состояние и версию данных','Выполните доступное действие и проверьте результат'],root:tool?.retained?'/settings':tool?workspaceRoot(workspaceRoute(tool.href)?.space.id??'')??tool.root:'/'}}

 if(pageGuides[path])return pageGuides[path];
 const product=path.match(/^\/products\/[^/]+(?:\/([^/]+))?$/);
 if(product&&productGuides[product[1]??''])return {...productGuides[product[1]??''],root:'/products'};
 if(/^\/tasks\/[^/]+$/.test(path))return {title:'Карточка задачи',purpose:'Контекст, обсуждение и результат выполнения.',steps:['Прочитайте задачу и связанные данные','Уточните исполнителя и срок','Зафиксируйте результат и статус'],root:'/tasks'};
 if(/^\/supply\/orders\/[^/]+$/.test(path))return {title:'Карточка заказа',purpose:'Состав заказа, сроки и документы поставки.',steps:['Проверьте состав и условия','Посмотрите сроки и остаток к получению','Выберите следующий шаг по заказу'],root:'/supply'};
 if(/^\/supply\/suppliers\/[^/]+$/.test(path))return {title:'Карточка поставщика',purpose:'Контакты, условия и связанные закупки.',steps:['Проверьте контакты и условия','Посмотрите предложения и заказы','Откройте нужный документ или действие'],root:'/supply'};
 return {title:routeFor(path)?.label??'Рабочее пространство',purpose:'Информация и действия текущего раздела.',steps:['Проверьте текущие данные','Выберите нужный объект','Откройте доступное действие']};
}
export function pageBreadcrumbs(href:string,permissions:string[]){
 const path=href.split('?')[0],guide=getPageGuide(href),owner=workspaceRoute(href)?.space;
 const ownerRoot=owner?workspaceRoot(owner.id):undefined;
 const root=ownerRoot??guide.root??sections.filter(s=>path===s.href||path.startsWith(s.href+'/')).sort((a,b)=>b.href.length-a.href.length)[0]?.href;
 const crumbs:{label:string;href?:string}[]=[];
 const home=routeFor('/');
 if(path!=='/')crumbs.push({label:'Главная',href:home&&allowed(home,permissions)?'/':undefined});
 const object=workspaceObject(path);
 // Section pages are siblings even when their URL prefixes overlap. Only
 // the section and an explicitly declared object belong in this ancestry.
 if(root&&root!=='/'&&root!==path){const route=routeFor(root);crumbs.push({label:owner?.label??route?.label??getPageGuide(root).title,href:route&&allowed(route,permissions)?root:undefined});}
 if(object&&(object.href!==path||object.label!==guide.title)){const route=routeFor(object.href);crumbs.push({label:object.label,href:route&&allowed(route,permissions)?object.href:undefined});}
 const product=path.match(/^(\/products\/[^/]+)\/[^/]+$/);
 if(product&&!pageGuides[product[1]]){const route=routeFor(product[1]);if(route&&allowed(route,permissions))crumbs.push({label:'Карточка товара',href:product[1]});}
 crumbs.push({label:guide.title});
 return crumbs;
}
