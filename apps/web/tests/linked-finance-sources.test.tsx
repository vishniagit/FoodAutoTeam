import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {LinkedFinanceSources} from '../features/finance/LinkedFinanceSources';
import {CashLabelRules} from '../features/finance/CashLabelRules';
import {CashCategoryCatalog} from '../features/finance/CashCategoryCatalog';
import {cashRoot,type CashDictionary} from '../features/finance/cash';
import {groupLinkedPreview,linkedSourcesRoot,linkedSourceStatus,type LinkedFinancePreview,type LinkedFinanceSource,type LinkedPreviewRow} from '../features/finance/linkedFinanceSources';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'local:owner',tenant_id:'test',roles:['head'],permissions:['finance.read','finance.write'],demo:false})}));
const scope='source-test',sourceId='ac433232-4f41-4525-974d-7c382775937e';
const dictionary:CashDictionary={payroll_access:true,accounts:[{code:'bank',name:'Расчётный счёт',version:1}],categories:[{code:'services',name:'Услуги',kind:'opex',direction:'out',pnl_code:'company_opex',version:0,active:true},{code:'income',name:'Прочие поступления',kind:'other_income',direction:'in',pnl_code:null,version:0,active:true},{code:'loan',name:'Займы',kind:'financing',direction:'both',pnl_code:null,version:0,active:true}]};
const originalSource:LinkedFinanceSource={id:sourceId,name:'Финансы команды',url:'https://docs.google.com/spreadsheets/d/fixture-finance/edit',version:3,enabled:false,private:true,selected_sheets:['затраты факт','план затрат','ДДС'],schedule:{hour:9,minute:0,timezone:'Europe/Moscow'},last_checked_at:'2026-11-10T07:00:00Z',last_success_at:'2026-11-10T07:00:00Z',last_changed_at:'2026-11-10T07:00:00Z',last_error_code:null,next_run_at:null,factual_data_date:'2026-11-03',latest_run_id:'run',initial_accepted_at:null,status:'needs_initial_review'};
const newRow:LinkedPreviewRow={id:'new',target_type:'operation',action:'new',reason:null,before:null,after:{paid_on:'2026-11-03',period:'2026-11-01',amount:'100.01',account:'bank',direction:'out',kind:'opex',category_code:'services',category:'Услуги',counterparty:'Новый сервис',source:{label:'Услуги из файла',sheet:'затраты факт',line:2}},target_id:null,target_version:null,issues:[],selected_default:true,can_apply:true};
const changed:LinkedPreviewRow={...newRow,id:'changed',action:'changed',selected_default:false,before:{amount:'200.02'},after:{...newRow.after,amount:'250.03',counterparty:'Изменённый сервис'},target_id:'payment',target_version:8};
const protectedRow:LinkedPreviewRow={...changed,id:'protected',action:'conflict',reason:'closed_month',after:{...newRow.after,counterparty:'Закрытый месяц'},can_apply:false};
const invalid:LinkedPreviewRow={...newRow,id:'invalid',action:'invalid',reason:'unknown_category',selected_default:false,can_apply:false,after:{...newRow.after,category_code:'unclassified',kind:'unclassified',category:'Лаборатория',source:{...newRow.after.source,label:'Лаборатория'}}};
let source=originalSource,listed:LinkedFinanceSource[]=[],preview:LinkedFinancePreview;
function base(path:string){
 if(path===linkedSourcesRoot)return {items:listed};
 if(path===linkedSourcesRoot+'/'+sourceId+'/runs')return {items:[{id:'run',source_id:sourceId,source_version:source.version,created_at:'2026-11-10T07:00:00Z',preview_hash:'a'.repeat(64),summary:preview.summary,applied_rows:0}],job:null};
 if(path===linkedSourcesRoot+'/runs/run/preview')return preview;
 if(path.startsWith(cashRoot+'/rules/labels'))return {items:[]};
 if(path===cashRoot+'/rules')return {items:[]};
 return {};
}
function show(children:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{children}</QueryClientProvider>)}
function mount(dict=dictionary){return show(<LinkedFinanceSources scope={scope} write dictionary={dict} onApplied={vi.fn()}/>)}
async function openReview(){fireEvent.click(await screen.findByRole('button',{name:'Проверить изменения'}));return screen.findByRole('region',{name:'Сравнение финансовой таблицы'})}
beforeEach(()=>{source={...originalSource};listed=[source];preview={id:'run',source_id:sourceId,source_version:3,preview_hash:'a'.repeat(64),can_apply:true,factual_data_date:'2026-11-03',summary:{new:1,changed:1,conflicts:1,invalid:1,unchanged:2},rows:[newRow,changed,protectedRow,invalid]};vi.mocked(api).mockReset().mockImplementation(async path=>base(path))});

it('creates a disabled source with an explicit link, three profiles and Moscow schedule without applying rows',async()=>{
 listed=[];vi.mocked(api).mockImplementation(async(path,method)=>path===linkedSourcesRoot&&method==='POST'?{...source,status:'queued'}:base(path));mount();fireEvent.click(await screen.findByRole('button',{name:'Подключить таблицу'}));
 fireEvent.change(screen.getByLabelText('Ссылка на Google-таблицу'),{target:{value:source.url}});fireEvent.click(screen.getByRole('button',{name:'Подключить и подготовить сравнение'}));
 await screen.findByRole('dialog',{name:'Проверка финансовой таблицы'});const call=vi.mocked(api).mock.calls.find(([path,method])=>path===linkedSourcesRoot&&method==='POST');expect(call?.[2]).toMatchObject({url:source.url,private:true,profile:'team_finance_v1',selected_sheets:['затраты факт','план затрат','ДДС'],schedule:{hour:9,minute:0,timezone:'Europe/Moscow'}});expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/apply'))).toBe(false);
});
it('selects only eligible new rows and keeps changed, protected and invalid rows untouched until chosen',async()=>{
 let body:Record<string,unknown>|undefined;vi.mocked(api).mockImplementation(async(path,method,data)=>{if(path.endsWith('/apply')&&method==='POST'){body=data as Record<string,unknown>;return {id:'app',source_id:sourceId,created:1,changed:1,unchanged:2,enabled:true,version:4}}return base(path)});mount();await openReview();
 const modified=screen.getByRole('checkbox',{name:/Изменённый сервис/}),closed=screen.getByRole('checkbox',{name:/Закрытый месяц/});expect(modified).toHaveProperty('checked',false);expect(closed).toHaveProperty('disabled',true);
 fireEvent.click(modified);fireEvent.click(screen.getByRole('checkbox',{name:'После применения включить ежедневную проверку'}));fireEvent.click(screen.getByRole('button',{name:'Применить выбранные и включить проверку'}));
 await waitFor(()=>expect(body).toBeTruthy());expect(body).toMatchObject({source_version:3,preview_hash:'a'.repeat(64),selected_rows:['changed','new'],activate:true});expect(body?.request_key).toEqual(expect.any(String));expect((body?.selected_rows as string[])).not.toContain('protected');expect((body?.selected_rows as string[])).not.toContain('invalid');
});
it('maps an unposted source label only after rule preview and sends its source scope and hash',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path===cashRoot+'/rules/label/preview')return {preview_hash:'rule-hash',version:0,operations:0,monthly_plans:0,amounts:{actual:'0.00',plan:'0.00',combined:'0.00'},protected_count:0};if(path===cashRoot+'/rules/label')return {reclassified:0,version:1};if(path.endsWith('/sync')&&method==='POST')return {id:'job',state:'queued'};return base(path)});mount();await openReview();
 fireEvent.click(await screen.findByRole('button',{name:'Выбрать статью'}));fireEvent.change(screen.getByLabelText('Статья системы для «Лаборатория»'),{target:{value:'services'}});
 expect(vi.mocked(api).mock.calls.some(([path])=>path===cashRoot+'/rules/label')).toBe(false);fireEvent.click(screen.getByRole('button',{name:'Проверить влияние правила'}));await screen.findByRole('region',{name:'Влияние правила'});
 expect(vi.mocked(api).mock.calls.some(([path])=>path===cashRoot+'/rules/label')).toBe(false);fireEvent.click(screen.getByRole('button',{name:'Подтвердить правило'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/sync'))).toBe(true));expect(api).toHaveBeenCalledWith(cashRoot+'/rules/label','POST',{label:'Лаборатория',direction:'out',category_code:'services',kind:'opex',source_id:sourceId,applies_to:'all',version:0,preview_hash:'rule-hash'});
});
it('preserves explicit choices on a 409 and cannot apply the obsolete preview again',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>{if(path.endsWith('/apply'))throw Object.assign(Error('Источник изменился — обновите сравнение'),{status:409});return base(path)});mount();await openReview();
 fireEvent.click(screen.getByRole('checkbox',{name:/Изменённый сервис/}));fireEvent.click(screen.getByRole('button',{name:'Применить выбранные строки'}));await screen.findByText('Источник изменился — обновите сравнение');expect(screen.getByRole('checkbox',{name:/Изменённый сервис/})).toHaveProperty('checked',true);expect(screen.getByRole('button',{name:'Применить выбранные строки'})).toHaveProperty('disabled',true);
});
it('separates checked time from factual data date and gives safe source error states',async()=>{
 mount();await screen.findByText('Финансы команды');expect(screen.getByText('Фактические операции по')).toBeTruthy();expect(screen.getByText('03.11.2026')).toBeTruthy();expect(screen.getAllByText('10.11.2026, 10:00').length).toBe(2);expect(linkedSourceStatus({...source,last_error_code:'schema_changed'}).label).toBe('Изменилась структура');
});
it('does not expose source configuration or read detailed previews without a personal financial grant',async()=>{
 mount({...dictionary,payroll_access:false});await screen.findByText('Финансы команды');expect(screen.queryByRole('button',{name:'Подключить таблицу'})).toBeNull();expect(screen.queryByRole('button',{name:'Проверить изменения'})).toBeNull();expect(screen.queryByText(source.url)).toBeNull();expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('/preview'))).toBe(false);
});
it('uses a fresh sync identity after success and keeps the same source version',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path.endsWith('/sync')&&method==='POST'?{id:'job',state:'queued'}:base(path));mount();fireEvent.click(await screen.findByRole('button',{name:'Проверить сейчас'}));await screen.findByRole('dialog',{name:'Проверка финансовой таблицы'});fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));fireEvent.click(await screen.findByRole('button',{name:'Проверить сейчас'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/sync'))).toHaveLength(2));const calls=vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/sync'));expect(calls[0][2]).toMatchObject({version:3});expect(calls[1][2]).toMatchObject({version:3});expect((calls[0][2] as {request_key:string}).request_key).not.toBe((calls[1][2] as {request_key:string}).request_key);
});
it('accepts a baseline with no changed rows without inventing an operation',async()=>{
 preview={...preview,rows:[],summary:{new:0,changed:0,conflicts:0,unchanged:2,invalid:0}};vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/apply')?{id:'app',source_id:sourceId,created:0,changed:0,unchanged:2,enabled:false,version:3}:base(path));mount();await openReview();fireEvent.click(screen.getByRole('button',{name:'Применить выбранные строки'}));await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/apply'))?.[2]).toMatchObject({selected_rows:[],activate:false}));
});
it('groups amounts with exact cents and keeps an invalid amount unknown',()=>{
 const groups=groupLinkedPreview([{...newRow,after:{...newRow.after,amount:'1234567890123456.78'}},{...newRow,id:'second',after:{...newRow.after,amount:'0.02'}}]);expect(groups[0].after).toBe('1234567890123456.80');expect(groupLinkedPreview([{...invalid,after:{...invalid.after,amount:null}}])[0].after).toBeNull();
});
it('maps income using a separately observed rule version for the selected purpose',async()=>{
 const label={label:'Поступления из файла',direction:'in' as const,count:2,amount:'31.00',version:4};vi.mocked(api).mockImplementation(async path=>{if(path===cashRoot+'/rules')return {items:[{id:'all',version:4,label:label.label,category_code:'income',kind:'other_income',direction:'in',source_id:null,applies_to:'all',match_text:'private-key'},{id:'plan',version:8,label:label.label,category_code:'loan',kind:'financing',direction:'in',source_id:null,applies_to:'plan',match_text:'private-key'}]};if(path===cashRoot+'/rules/label/preview')return {preview_hash:'rule-hash',version:8,operations:0,monthly_plans:1,amounts:{actual:'0.00',plan:'31.00',combined:'31.00'},protected_count:0};return base(path)});
 show(<CashLabelRules scope={scope} dictionary={dictionary} previewLabels={[label]} onSaved={vi.fn()}/>);const edit=await screen.findByRole('button',{name:'Выбрать статью'});await waitFor(()=>expect(edit).toHaveProperty('disabled',false));fireEvent.click(edit);fireEvent.change(screen.getByLabelText('Статья системы для «'+label.label+'»'),{target:{value:'loan'}});fireEvent.change(screen.getByLabelText('Какие суммы разнести для «'+label.label+'»'),{target:{value:'plan'}});fireEvent.click(screen.getByRole('button',{name:'Проверить влияние правила'}));await screen.findByRole('region',{name:'Влияние правила'});expect(api).toHaveBeenCalledWith(cashRoot+'/rules/label/preview','POST',{label:label.label,direction:'in',category_code:'loan',kind:'financing',applies_to:'plan',version:8});
});
it('creates a cash-only tax article with no automatic P&L destination',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path===cashRoot+'/dictionary/categories'&&method==='POST'?{}:base(path));show(<CashCategoryCatalog scope={scope} dictionary={dictionary} onSaved={vi.fn()}/>);fireEvent.click(screen.getByText('Справочник статей'));fireEvent.click(screen.getByRole('button',{name:'Создать статью'}));const form=screen.getByRole('dialog',{name:'Новая статья финансов'});fireEvent.change(within(form).getByLabelText('Название статьи'),{target:{value:'Налоговый платёж'}});fireEvent.change(within(form).getByLabelText('Назначение статьи'),{target:{value:'tax'}});expect(within(form).queryByLabelText('Статья управленческого P&L')).toBeNull();fireEvent.click(within(form).getByRole('button',{name:'Сохранить статью'}));await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path,method])=>path.endsWith('/dictionary/categories')&&method==='POST')?.[2]).toMatchObject({kind:'tax',direction:'out',pnl_code:null}));
});

it('retries an uncertain apply with the identical identity and locks changes to the selection',async()=>{
 let attempts=0;vi.mocked(api).mockImplementation(async(path)=>{if(path.endsWith('/apply')){if(++attempts===1)throw Error('Связь прервалась');return {id:'app',source_id:sourceId,created:1,changed:0,unchanged:0,enabled:false,version:3}}return base(path)});mount();await openReview();fireEvent.click(screen.getByRole('button',{name:'Применить выбранные строки'}));await screen.findByText('Связь прервалась');expect(screen.getByRole('checkbox',{name:/Изменённый сервис/})).toHaveProperty('disabled',true);fireEvent.click(screen.getByRole('button',{name:'Применить выбранные строки'}));await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/apply'))).toHaveLength(2));const writes=vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/apply'));expect(writes[0][2]).toEqual(writes[1][2]);
});
it('makes acknowledging a removed source row distinct from deleting its payment',async()=>{
 preview={...preview,rows:[{...changed,id:'missing',action:'conflict',reason:'missing_from_source',review_action:'acknowledge_missing'}],summary:{new:0,changed:0,conflicts:1,invalid:0,unchanged:0}};mount();await openReview();expect(screen.getByText('Подтвердить отсутствие')).toBeTruthy();expect(screen.getByText('Строка отсутствует')).toBeTruthy();expect(screen.getByText(/Подтверждение сохранит платёж в журнале/)).toBeTruthy();expect(vi.mocked(api).mock.calls.some(([,method])=>method==='DELETE')).toBe(false);
});
