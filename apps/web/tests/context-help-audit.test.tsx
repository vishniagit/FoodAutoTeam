import {readFileSync} from 'node:fs';
import {act,fireEvent,render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {contextHelpRegistry,helpMoney,helpValue,pageHelp} from '../lib/contextHelp';
import {contextHelpAuditCases} from '../lib/contextHelpCoverage';
import {PRODUCT_TABS} from '../lib/productTabs';
import {HelpField} from '../ui/ContextHelp';
import {Select,DateInput} from '../ui/FormControls';
import {scenarioResultHelp,financeMetricHelp} from '../features/finance/contextHelp';
import {ProductTile} from '../features/products/ProductRegistryTile';
import {SalesAnalytics} from '../features/sales/SalesAnalytics';
import type {CalculationPreview} from '../features/finance/calculations';
import type {FinanceOverview} from '../features/finance/Finance';
import type {Product} from '../features/products/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:[]})}));
const knowledge={items:[{id:'guide',code:'guide-supply',archived:false,readable:true,sections:[{key:'planning',title:'Планирование',text:'Условия'}]}]};
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue(knowledge)});
function show(children:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{children}</QueryClientProvider>)}

it('defines content rating, price index, EAN, consumption and cost uplift with their actual units',()=>{
 const rating=contextHelpRegistry['products-content-audit.d9273e82'];expect(rating.description).toContain('до 100');expect(rating.description).not.toContain('Оценка покупателей');expect(rating.formula).toContain('известных оценок');expect(rating.caveat).toContain('ниже 60');
 for(const id of ['sales-price-preview.07e8876d','products-product-tabs.07e8876d'] as const){expect(contextHelpRegistry[id].description).toContain('Безразмерное');expect(contextHelpRegistry[id].caveat).toContain('WB')}
 expect(contextHelpRegistry['products-product-details.057d1674'].description).toContain('EAN-13');
 expect(contextHelpRegistry['finance-calculation-costs.2b944228'].formula).toContain('норма расхода × цена');
 expect(contextHelpRegistry['finance-calculation-costs.367e2792'].description).toContain('материала');
 expect(contextHelpRegistry['finance-lot-costs.3aaf35d6'].formula).toContain('× 100 %');
 expect(contextHelpRegistry['monthly-adoption-workspace.3cee6cdf'].formula).toContain('число операций × норматив');
 expect(contextHelpRegistry['finance-wb-finance.77cc9b39'].caveat).toContain('полноту');
});
it('has no catalog boilerplate on unrelated metrics and keeps all 20 audited UI boundaries',()=>{
 for(const [id,e]of Object.entries(contextHelpRegistry))if(!id.startsWith('workspace-tool-directory'))expect(e.description,id).not.toBe('Каталог дополнительных инструментов с поиском. Обычно они не нужны в ежедневной работе.');
 expect(contextHelpAuditCases.map(c=>c.audit)).toEqual(Array.from({length:20},(_,i)=>i+1));
 const inventory=JSON.parse(readFileSync('../../docs/context-help-coverage.json','utf8'));
 expect(inventory.productTabs).toEqual(PRODUCT_TABS.map(([key,label])=>({key:key||'overview',label})));
 expect(inventory.audited.map(({audit,files,ids}:{audit:number;files:string[];ids:string[]})=>({audit,files,ids}))).toEqual(contextHelpAuditCases);
 for(const [tab]of PRODUCT_TABS)expect(pageHelp('/products/test'+(tab?'/'+tab:'')),tab).toBeTruthy();
 expect(pageHelp('/products/test/data')?.knowledge.section).toBe('mapping');
});
it('keeps native field labels, values and changes independent from help buttons',async()=>{
 const onChange=vi.fn();show(<form><HelpField help={{id:'procurement.moq'}}>MOQ, шт.<input name="quantity" defaultValue="108" onChange={onChange}/></HelpField><Select label="Упаковка" help={{id:'product.packaging'}} defaultValue="pack"><option value="pack">Упаковка</option></Select><DateInput label="Годен до" help={{id:'receipt.expires'}} defaultValue="2027-01-01"/><button type="submit">Сохранить</button></form>);
 const quantity=screen.getByRole('textbox',{name:'MOQ, шт.'}) as HTMLInputElement;expect(quantity.value).toBe('108');expect(screen.getByRole('combobox',{name:'Упаковка'})).toBeTruthy();expect(screen.getByLabelText('Годен до').getAttribute('type')).toBe('date');
 expect(document.querySelector('label button,button button,a button,button a')).toBeNull();expect(api).not.toHaveBeenCalled();
 fireEvent.change(quantity,{target:{value:'120'}});expect(onChange).toHaveBeenCalledOnce();
 await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Пояснение: MOQ — минимальная партия'}))});
 expect(screen.getByRole('dialog').textContent).toContain('нижнюю границу');expect(quantity.value).toBe('120');expect(api).toHaveBeenCalledOnce();expect(vi.mocked(api).mock.calls[0][0]).toBe('/v2/team/knowledge');
});
it('explains all custom product tiles and reveals no money when the finance prop is false',async()=>{
 const product={id:'sku',brand:'',ean:null,status:'active',version:1,returns:0,is_bundle:false,name:'Проверочный товар',code:'DEMO',category:'Еда',channels:{},photo_url:null,days_stock:'13',stock:26,stock_complete:false,units:12,revenue:'1234.56',sales_complete:false,unit_factor_confirmed:false,updated_at:'2026-10-23T10:00:00Z',attention:[]} as Product;
 const {container}=show(<ProductTile product={product} href="/products/sku" range={{since:'2026-10-01',until:'2026-10-20'}} selectable={false} selected={false} onSelected={()=>{}} finance={false}/>);
 expect(screen.queryByText('Выручка')).toBeNull();expect(container.textContent).not.toContain('1234');expect(api).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Пояснение: Запас в днях'}));const dialog=screen.getByRole('dialog');expect(dialog.textContent).toContain('меньше 14');expect(dialog.textContent).toContain('30 дней');expect(dialog.textContent).toContain('не полностью');expect(container.querySelector('a button,button a')).toBeNull();
});
it('formats server scenario results and operands without calculating another result',()=>{
 const preview:CalculationPreview={kind:'economics',inputs:{price:'1000.99',units:3,overhead:'20.01',as_of:'2026-10-21',source_ref:'Счёт'},cost:null,cost_is_plan:true,preview_hash:'x',result:{state:'ready',profit:'999.99',margin_pct:'12.34',period_after_overhead:'500.01',breakdown:[{label:'Цена продавца',amount:'1000.99'},{label:'Себестоимость',amount:'300.01'}]}};
 const profit=scenarioResultHelp(preview,0).context!;expect(profit.value).toBe('999.99');expect(profit.calculation).toContain('999,99');expect(profit.calculation).toContain('300,01');expect(profit.warnings?.join(' ')).toContain('плановая');
 expect(scenarioResultHelp(preview,1).context?.unit).toBe('percent');expect(scenarioResultHelp(preview,4).context?.calculation).toContain('500,01');
 const unknown=scenarioResultHelp({...preview,result:{state:'blocked',profit:null,reasons:['Нет стоимости']}},0).context!;expect(unknown.value).toBeNull();expect(unknown.calculation).toBeUndefined();expect(unknown.warnings).toContain('Нет стоимости');
 const launch={...preview,kind:'launch' as const,inputs:{contribution_per_unit:'10.09',monthly_units:10,batch_units:100},result:{state:'ready',monthly_contribution:'100.91',investment:'500.01',payback_months:'4.95',sell_through_months:'10.00'}};
 expect(scenarioResultHelp(launch,1).context?.calculation).toContain('100,91');expect(scenarioResultHelp(launch,2).context?.unit).toBe('number');
});
it('does not describe partial gross profit as full payout minus unknown cost',()=>{
 const overview={since:'2026-10-01',until:'2026-10-31',total:{profit:null,profit_known:'123.45',complete:false,cost_coverage:'75'},providers:[],gaps:[]} as unknown as FinanceOverview;
 const help=financeMetricHelp(overview,'profit').context!;expect(help.value).toBe('123.45');expect(help.calculation).toBeUndefined();expect(help.complete).toBe(false);expect(help.warnings?.join(' ')).toContain('Частичная прибыль');
});

it('preserves fine unit prices without rounding a known amount to zero',()=>{expect(helpMoney('0.000001','RUB',6)).toBe('0,000001\u00a0₽');expect(helpValue({value:'10.090001',unit:'money',precision:6})).toBe('10,090001\u00a0₽')});

it('keeps the long sales growth explanation in explicit help instead of a native hover title',async()=>{
 show(<SalesAnalytics products={[]} since="2026-10-01" until="2026-10-31" net="0" complete previousComplete/>);
 expect(screen.getByText('растут 0 · падают 0').getAttribute('title')).toBeNull();
 const title=contextHelpRegistry['sales-sales-analytics.955ef428'].title;
 await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Пояснение: '+title}))});
 expect(screen.getByRole('dialog').textContent).toContain('рост включает товары с продажами только в текущем периоде');
});
