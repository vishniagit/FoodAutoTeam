import {readdirSync,readFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {expect,it} from 'vitest';
import {contextHelpRegistry,helpMoney,pageHelp} from '../lib/contextHelp';
import {pageRegistry} from '../lib/navigation/registry';
import {retainedTools} from '../lib/retainedTools';
import {financeMetricHelp,opexMetricHelp,wbMetricHelp} from '../features/finance/contextHelp';
import type {FinanceOverview} from '../features/finance/Finance';
import type {OpexReport} from '../features/finance/opex';
import type {WbOverview} from '../features/finance/wbFinance';

it('resolves every help ID and article anchor, including tools, query routes and product tabs',()=>{
 const folder=resolve(process.cwd(),'../../docs/knowledge/blocks');
 const docs=new Map(readdirSync(folder).map(file=>{const text=readFileSync(join(folder,file),'utf8');return [text.match(/^code: (.+)$/m)![1],new Set([...text.matchAll(/^## .+ \{#([^}]+)\}$/gm)].map(m=>m[1]))]}));
 const check=(entry:{knowledge:{code:string;section:string}}|undefined,source:string)=>{expect(entry,source).toBeTruthy();expect(docs.get(entry!.knowledge.code)?.has(entry!.knowledge.section),source).toBe(true)};
 for(const [id,entry] of Object.entries(contextHelpRegistry)){check(entry,id);expect(entry.description.length,id).toBeGreaterThan(10);expect(entry.caveat.length,id).toBeGreaterThan(10)}
 for(const page of pageRegistry)check(pageHelp(page.href),page.href);
 for(const tool of retainedTools)check(pageHelp('/tools/'+tool.id),tool.id);
 for(const tab of ['','sales','economics','content','stock','supply','documents','history'])check(pageHelp('/products/sku-test'+(tab?'/'+tab:'')),tab);
 const visit=(directory:string)=>{for(const item of readdirSync(directory,{withFileTypes:true})){const path=join(directory,item.name);if(item.isDirectory())visit(path);else if(/\.tsx?$/.test(path)){const source=readFileSync(path,'utf8');for(const match of source.matchAll(/\bid\s*:\s*'([\w-]+\.[\w.-]+)'/g))if(/help|Help/.test(source))expect(match[1] in contextHelpRegistry,path+': '+match[1]).toBe(true)}}};
 visit(resolve(process.cwd(),'features'));visit(resolve(process.cwd(),'components'));
});
it('formats missing values and decimal money without losing kopecks or signs',()=>{
 expect(helpMoney(null)).toBe('неизвестно');expect(helpMoney(undefined)).toBe('неизвестно');expect(helpMoney('')).toBe('неизвестно');
 expect(helpMoney('0.00')).toBe('0,00\u00a0₽');expect(helpMoney('-300.09')).toBe('−300,09\u00a0₽');expect(helpMoney('9007199254740993.01').replace(/\s/g,'')).toBe('9007199254740993,01₽');
});
const finance:FinanceOverview={since:'2026-10-01',until:'2026-10-31',total:{revenue:'1000.99',fees:'-200.49',payout:'800.50',cogs:'300.09',profit:'500.41',profit_known:'500.41',complete:false,cost_coverage:'95',opex:'100.10',opex_count:1,profit_after_opex:'450.31',ads_adjustment:'50.00',ads_source:'bank',opex_accrual_since:'2026-10-01',opex_accrual_until:'2026-10-31'},providers:[{provider:'wb',label:'WB',name:'WB',source:'финансовый отчёт',complete:false,revenue:'1000.99',payout:'800.50',fees:'-200.49',lines:[],unknown:[]}],products:[],groups:[],gaps:[{key:'period',title:'Неполный отчёт WB',description:'Нужна загрузка'}]};
it('uses signed API operands, the returned period and ad policy without calculating a new total',()=>{
 const gross=financeMetricHelp(finance,'profit').context!;expect(gross.calculation).toContain('800,50');expect(gross.calculation).toContain('300,09');expect(gross.calculation).toContain('500,41');expect(gross.since).toBe('2026-10-01');expect(gross.complete).toBe(false);
 const payout=financeMetricHelp(finance,'payout').context!;expect(payout.calculation).toContain('−200,49');
 const after=financeMetricHelp(finance,'afterOpex').context!;expect(after.calculation).toContain('50,00');expect(after.calculation).toContain('450,31');expect(after.warnings?.join(' ')).toContain('банковская');
 // A server-supplied result is displayed even if the operands are inconsistent.
 expect(financeMetricHelp({...finance,total:{...finance.total,profit:'999.99'}},'profit').context!.calculation).toContain('999,99');
 const missing=financeMetricHelp({...finance,total:{...finance.total,profit:null,opex:null,ads_source:'unresolved',accrual_compatible_window:false}},'afterOpex').context!;expect(missing.warnings?.join(' ')).toContain('полный календарный месяц');expect(missing.warnings?.join(' ')).toContain('не выбран');
});
it('does not reveal partial WB totals while reports are unavailable',()=>{
 const report={ready:false,since:'2026-09-01',until:'2026-09-30',currency:'RUB',source:{origin:'api'},quality:['Не хватает отчёта'],total:{profit:'999'}} as WbOverview;
 expect(wbMetricHelp(report,'profit').context!.value).toBeUndefined();expect(wbMetricHelp(report,'profit').context!.calculation).toBeUndefined();
});
it('uses the calendar month count returned by the API and updates with the response period',()=>{
 const report={since:'2026-01-31',until:'2026-02-01',total:'3000.00',months:2,monthly_average:'1500.00'} as OpexReport;
 const context=opexMetricHelp(report,'monthly_average').context!;expect(context.calculation).toContain('/ 2 календарных месяцев');expect(context.calculation).toContain('1\u00a0500,00');
 expect(opexMetricHelp({...report,until:'2026-03-01',months:3,monthly_average:'1000.00'},'monthly_average').context!.until).toBe('2026-03-01');
});

it('keeps money, percentages and counts distinct for source-specific metrics',()=>{
 const ozon=contextHelpRegistry['finance-ozon-fees.ba594dc9'];expect(ozon.formula).toContain('× 100 %');expect(ozon.description).toContain('процент');
 expect(contextHelpRegistry['finance-ozon-fees.fb958572'].description).toContain('Денежная сумма');
 const effect=Object.entries(contextHelpRegistry).find(([id,entry])=>id.startsWith('sales-price-effect.')&&entry.title==='Выручка хуже площадки')![1];expect(effect.description).toContain('Количество изменений');
 const month=Object.entries(contextHelpRegistry).find(([id,entry])=>id.startsWith('sales-month.')&&entry.title==='Выручка в день')![1];expect(month.description).toContain('14 дней');
 const daily=Object.entries(contextHelpRegistry).find(([id,entry])=>id.startsWith('sales-sales-analytics.')&&entry.title==='Выручка в день')![1];expect('formula' in daily?daily.formula:undefined).toContain('календарных дней');
 expect(contextHelpRegistry['finance-workspace.23f1e5f0'].description).toContain('Максимальная доля рекламы');
});
