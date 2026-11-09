import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {CandidateEconomics,CandidateIdea} from '../features/discovery/CandidateEconomics';
import {Research} from '../features/discovery/Research';
import {ResearchBrief} from '../features/discovery/ResearchBrief';
import {Ideas} from '../features/products/Ideas';
import {api} from '../lib/api';
import type {AssessmentInputs,Candidate} from '../features/discovery/types';
const nav=vi.hoisted(()=>({query:''}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(nav.query),useRouter:()=>({push:vi.fn()})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'u',tenant_id:'demo',roles:['head'],role_names:{head:'Руководитель'},permissions:['ideas.read','ideas.write','catalog.read','finance.read','suppliers.write']})}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));
const request=vi.mocked(api);
const c:Candidate={id:'c',search_id:'s',name:'Новая гранола',summary:'Продуктовая возможность',source_url:'https://factory.example/',facts:[],unknowns:['Цена'],notes:'',status:'new',supplier_id:null,version:3};
const input:AssessmentInputs={name:'Основной вариант',channel:'wb',unit:'Упаковка 250 г',price:'500',cost:'120',fees_pct:'20',ads_pct:'10',logistics:'30',fulfillment:'10',returns_unit:'5',tax_unit:'15',other_per_unit:'10',setup_cost:'10000',freight:'5000',working_capital:'20000',batch_units:1000,moq:500,pack_units:10,monthly_units:200,shelf_life_days:180,source_ref:'КП №12, расчёт площадки и налоги',demand_evidence:'План продакта',source_checked:true,manufacturer_ids:[],analog_basis_id:null};
const result={state:'scenario',unit:input.unit,currency:'RUB',missing:[],warnings:[],contribution:'160.00',preliminary_contribution:'280.00',margin_pct:'32.00',investment:'155000.00',monthly_contribution:'32000.00',payback_months:'4.84',sell_through_months:'5.00',break_even_price:'271.43',break_even_units:94};
const snapshot={inputs:input,result,preview_hash:'a'.repeat(64),source_hash:'b'.repeat(64)};
const assessment={id:'a',revision:1,created_at:'2026-11-04T12:00:00Z',snapshot,has_new_data:false};
const brief={mode:'opportunities' as const,query:'Найти новую гранолу',category:'Бакалея',geography:'Россия',requirements:[]};
const run={id:'s',brief,status:'completed',progress:'Готово',version:1,created_at:'2026-11-04T12:00:00Z',error:null,sources:[],candidates:[{...c,assessment}],reserved_cost:'0',estimated_cost:'0'};
function mount(node:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>)}
beforeEach(()=>{nav.query='';request.mockReset().mockImplementation(async(path,method)=>{if(path.includes('/assessments')&&!method)return {items:[],version:3,has_more:false};if(path.endsWith('/assessment-preview'))return snapshot;if(path.endsWith('/assessments'))return {...assessment,version:4};throw Error(path)});});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

it('keeps unknown amounts empty and sends null instead of zero',async()=>{
 mount(<CandidateEconomics candidate={c} done={vi.fn()}/>);
 fireEvent.change(screen.getByLabelText('Единица расчёта'),{target:{value:'Набор 3 × 100 г'}});fireEvent.change(screen.getByLabelText('Основания цены, расходов и налогов'),{target:{value:'Нужно получить КП'}});
 expect((screen.getByLabelText('Себестоимость, ₽') as HTMLInputElement).value).toBe('');
 fireEvent.click(screen.getByRole('button',{name:'Рассчитать'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/v2/discovery/candidates/c/assessment-preview','POST',expect.objectContaining({inputs:expect.objectContaining({cost:null,fees_pct:null,tax_unit:null,unit:'Набор 3 × 100 г'})})));
});

it('invalidates preview after editing and preserves the request key on a lost save response',async()=>{
 let attempts=0;request.mockImplementation(async(path,method)=>{if(path.includes('/assessments')&&!method)return {items:[],version:3,has_more:false};if(path.endsWith('assessment-preview'))return snapshot;if(++attempts===1)throw Object.assign(Error('Ответ потерян'),{status:503});return {...assessment,version:4}});
 mount(<CandidateEconomics candidate={{...c,assessment}} done={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Рассчитать'}));await screen.findByRole('region',{name:'Результат экономики кандидата'});fireEvent.click(screen.getByRole('button',{name:'Сохранить ревизию'}));await screen.findAllByText('Ответ потерян');fireEvent.click(screen.getByRole('button',{name:'Сохранить ревизию'}));await screen.findByText('Ревизия сохранена');
 const saves=request.mock.calls.filter(([p,m])=>p.endsWith('/assessments')&&m==='POST');expect(saves).toHaveLength(2);expect(saves[0][2]).toEqual(saves[1][2]);
 fireEvent.change(screen.getByLabelText('Цена продавца, ₽'),{target:{value:'510'}});expect((screen.getByRole('button',{name:'Сохранить ревизию'}) as HTMLButtonElement).disabled).toBe(true);
});

it('rebases an actual conflict without losing entered values',async()=>{
 request.mockImplementation(async(path,method)=>{if(path.includes('/assessments')&&!method)return {items:[],version:8,has_more:false};if(path.endsWith('assessment-preview'))return snapshot;throw Object.assign(Error('Конфликт версии'),{status:409})});
 mount(<CandidateEconomics candidate={{...c,assessment}} done={vi.fn()}/>);
 fireEvent.change(screen.getByLabelText('Цена продавца, ₽'),{target:{value:'550'}});fireEvent.click(screen.getByRole('button',{name:'Рассчитать'}));await screen.findByRole('region',{name:'Результат экономики кандидата'});fireEvent.click(screen.getByRole('button',{name:'Сохранить ревизию'}));fireEvent.click(await screen.findByRole('button',{name:'Обновить версию, сохранив введённое'}));
 expect((screen.getByLabelText('Цена продавца, ₽') as HTMLInputElement).value).toBe('550');await waitFor(()=>expect((screen.getByRole('button',{name:'Сохранить ревизию'}) as HTMLButtonElement).disabled).toBe(true));
});

it('offers product ideas separately from supplier promotion and shows known economics',async()=>{
 nav.query='research=s';request.mockImplementation(async path=>path.startsWith('/v2/discovery?')?{settings:{configured:false,enabled:false,usage:{runs:0,reserved:'0'}},items:[],saved:[],can_write:true,can_promote:true}:run);
 mount(<Research/>);await screen.findByRole('heading',{name:'Новая гранола'});
 expect(screen.queryByRole('button',{name:'Добавить в поставщики'})).toBeNull();expect((screen.getByRole('button',{name:'Передать в идеи'}) as HTMLButtonElement).disabled).toBe(false);
 fireEvent.click(screen.getByRole('checkbox',{name:'В сравнение'}));expect(within(screen.getByRole('table')).getByText('160')).toBeTruthy();
});

it('keeps stale saved scenarios visible and requires recalculation before promotion',async()=>{
 nav.query='research=s';request.mockImplementation(async path=>path.startsWith('/v2/discovery?')?{settings:{configured:false,enabled:false,usage:{runs:0,reserved:'0'}},items:[],saved:[],can_write:true,can_promote:true}:{...run,candidates:[{...c,assessment:{...assessment,has_new_data:true}}]});
 mount(<Research/>);await screen.findByRole('button',{name:'Пересчитать экономику'});expect((screen.getByRole('button',{name:'Передать в идеи'}) as HTMLButtonElement).disabled).toBe(true);
});

it('keeps the exact candidate version and assessment when creating an idea',async()=>{
 request.mockResolvedValue({idea_id:'new-idea'});mount(<CandidateIdea candidate={{...c,assessment}} done={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Создать черновик идеи'}));await screen.findByRole('link',{name:'Открыть идею'});
 expect(request).toHaveBeenCalledWith('/v2/discovery/candidates/c/idea','POST',{version:3,assessment_id:'a',title:c.name,concept:c.summary});
});

it('prepares a reviewed analog brief without starting an external search',async()=>{
 const apply=vi.fn();request.mockImplementation(async(path,method)=>method==='POST'?{basis_id:'basis',since:'2026-10-01',until:'2026-10-28',proposed_brief:brief,products:[],sales:[],reviews_available:false,review_topics:{clusters:[],truncated_selection:false}}:{categories:['Бакалея'],products:[{id:'sku',code:'GR',name:'Гранола'}],has_more:false});
 mount(<ResearchBrief category="Бакалея" apply={apply}/>);fireEvent.click(await screen.findByRole('checkbox',{name:'GR · Гранола'}));fireEvent.click(screen.getByRole('button',{name:'Подготовить бриф'}));fireEvent.click(await screen.findByRole('button',{name:'Использовать бриф'}));
 expect(apply).toHaveBeenCalledWith({...brief,basis_id:'basis'});expect(request.mock.calls.some(([p])=>p.endsWith('/searches'))).toBe(false);
});

it('lets a low-margin idea reach the committee while showing research evidence',async()=>{
 const idea={id:'i',title:'Новая гранола',concept:'Описание',status:'draft',status_label:'Черновик',reason:'',version:2,price:'150',cost:'120',fees_pct:'20',min_margin_pct:'20',margin:'0',profit:'0',margin_ok:false,score:'0',factors:[],launch:null,sku_id:null,rejected_before:0,research:{search_id:'s',source_url:c.source_url,assessment:snapshot}};
 request.mockResolvedValue({items:[idea],factors:[],can:{edit:true,decide:true}});mount(<Ideas/>);const submit=await screen.findByRole('button',{name:'На комитет'});expect((submit as HTMLButtonElement).disabled).toBe(false);expect(screen.getByText('Исследование и основания выбора')).toBeTruthy();fireEvent.click(submit);await waitFor(()=>expect(request).toHaveBeenCalledWith('/ideas/i','PATCH',{version:2,action:'submit',reason:''}));
});
