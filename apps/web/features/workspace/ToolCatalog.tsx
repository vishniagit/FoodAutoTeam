'use client';
import {useState} from 'react';
import Link from 'next/link';
import {PageHeader} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import {serviceTools,retainedAllowed} from '../../lib/retainedTools';
import {textMatches} from '../../lib/textSearch';
import {stepDescriptions} from '../../lib/workspaceScenarios';
import {useSession} from './AppShell';
import {useModuleVisibility} from './ModuleVisibility';
import styles from './SettingsPages.module.css';
/** One line on what each tool is for: the workspace scenario text where it exists, otherwise a short
 * summary written for this catalogue (worth checking with the owner). The catalog search also looks here. */
const SUMMARY:Record<string,string>={
 'personal-delivery':'Ваши уведомления и их доставка','team-digests':'Сводки для команды по расписанию','task-transitions':'Кто и когда менял статусы задач',
 'sku-matrix':'Выгрузка и загрузка товаров в Excel','import-defects':'Ошибки при загрузке данных товаров','quality-expiry':'Когда истекают сертификаты и декларации',
 'core-field-provenance':'Откуда взято каждое поле карточки','compliance':'Сертификаты, декларации и протоколы','quality':'Пробелы и ошибки в данных товаров',
 'catalog-quality':'Как менялась полнота справочника','catalog-extended-export':'Полная выгрузка справочника в Excel',
 'sku-launch':'Путь новинки от идеи до карточки','content-experiments':'Какая версия карточки продаёт лучше','packaging':'Макеты и согласование упаковки',
 'content-quality':'Полнота фото, описаний и характеристик','radar':'Идеи новинок из рынка и отзывов','designer':'Дизайн карточек и упаковки',
 'buyer-conversations':'Вопросы покупателей и ответы на них','price-economics':'Из чего складываются цена и маржа','change-reviews':'Проверка изменений цен и ставок',
 'review-analysis':'О чём пишут в отзывах','data-marts':'Готовые срезы данных для анализа','sales':'Подробные продажи по площадкам',
 'supplier-sku-conditions':'Цены, сроки и минимальные партии поставщиков','supply-risk':'Какие поставки могут опоздать','disposal':'Списание просроченных и бракованных партий',
 'quarantine':'Партии, задержанные до проверки','forecast-decisions':'Принятые и отклонённые прогнозы закупок','forecast-quality':'Насколько прогноз совпал с продажами',
 'forecast-automation':'Когда прогноз проверяется автоматически','finance-mapping':'Статьи площадок и статьи учёта','order-payments':'Когда и сколько платить поставщикам',
 'finance':'Подробные финансовые операции','lot-allocations':'Как затраты делятся между партиями',
 'automatic-capture':'Отчёты, которые собираются сами','process-uat':'Проверка процессов по ролям','effort':'Сколько времени занимает работа',
 'monthly-adoption':'Как команда пользуется системой по месяцам','knowledge':'Инструкции и правила команды',
 'marketplace-sources':'Загрузки WB, Ozon, Яндекс Маркета и их ошибки','pii-lifecycle':'Сроки хранения данных покупателей','automation':'Правила, которые создают задачи',
 'request-metrics':'Скорость и ошибки запросов к площадкам','queue-health':'Фоновая обработка событий','retention':'Сколько хранится служебная история',
 'assistant-tools':'Что умеет помощник','ai-gateway':'Сколько стоят запросы к ИИ','prompts':'Тексты запросов к ИИ и их проверки',
 'onboarding':'Что готово к работе команды','streams':'Расписание и состояние загрузок',
};
const NOTE:Record<string,string>={...SUMMARY,...stepDescriptions};
/** All service tools the person may open, grouped by section, with one line each and a search. */
export function ToolCatalog(){
 const user=useSession(),[query,setQuery]=useState(''),{hiddenModules,visible}=useModuleVisibility();
 const all=[...serviceTools.filter(tool=>retainedAllowed(tool,user,hiddenModules)),...(user.permissions.includes('design.read')?[{id:'designer',href:'/products/designer',label:'Студия дизайнера',spaceLabel:'Новые продукты'}]:[])].filter(tool=>visible(tool.href));
 const found=all.filter(tool=>textMatches(query,tool.label,tool.spaceLabel,NOTE[tool.id]));
 const groups=[...new Set(found.map(tool=>tool.spaceLabel))].map(space=>({space,tools:found.filter(tool=>tool.spaceLabel===space)}));
 return <div><PageHeader title="Служебные инструменты" subtitle={`${all.length} инструментов по разделам: редкие задачи, проверки и выгрузки`}/>
  <div className={styles.search}><SearchInput type="search" label="Поиск служебных инструментов" placeholder="Название, раздел или задача" value={query} onValueChange={setQuery}/>{query.trim()&&found.length>0&&<span className={styles.muted} role="status">Найдено: {found.length} из {all.length}</span>}</div>
  {found.length?<div className={styles.catalog} aria-label="Служебные инструменты" role="region">{groups.map((g,i)=><section key={g.space} aria-labelledby={'tool-group-'+i}><h2 id={'tool-group-'+i}>{g.space}<small>{g.tools.length}</small></h2><ul>{g.tools.map(tool=><li key={tool.id}><Link className={styles.tool} href={tool.href}><span>{tool.label}</span>{NOTE[tool.id]&&<small>{NOTE[tool.id]}</small>}</Link></li>)}</ul></section>)}</div>
   :<p role="status">По вашему запросу инструменты не найдены.</p>}
 </div>;
}
