import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Research} from '../features/discovery/Research';
import {Development} from '../features/discovery/Development';
import {api} from '../lib/api';
import {notificationHref} from '../lib/notificationHref';
const nav=vi.hoisted(()=>({query:'',push:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(nav.query),useRouter:()=>({push:nav.push})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'u',tenant_id:'demo',roles:['head'],role_names:{head:'Руководитель'},permissions:['catalog.read','ideas.read','ideas.write','development.read','suppliers.read','suppliers.write','finance.read','samples.read','procurement.read','compliance.read','crm.read']})}));
const brief={mode:'manufacturers',query:'Гранола под СТМ',category:'Бакалея',geography:'Россия и ЕАЭС',requirements:[]};
const candidate=(i:number)=>({id:'c'+i,search_id:'r1',name:'Фабрика '+i,source_url:'https://factory'+i+'.example/',summary:'Кандидат требует проверки',facts:[],unknowns:['Цена','Минимальная партия'],notes:'',status:'new',supplier_id:null,version:1});
const run={id:'r1',brief,status:'partial',progress:'Нужна проверка источников',version:1,created_at:'2026-10-18T10:00:00Z',error:'Ответ ИИ не прошёл проверку',reserved_cost:'10',estimated_cost:'2',sources:[{url:'https://factory0.example/',title:'Фабрика 0',excerpt:'Производим гранолу.',kind:'search_snippet',retrieved_at:'2026-10-18T10:00:00Z'}],candidates:Array.from({length:6},(_,i)=>candidate(i))};
const overview={settings:{configured:false,enabled:false,version:0,monthly_runs:100,monthly_budget:'1000',run_reserve:'10',can_configure:true,usage:{runs:0,reserved:'0',month:'2026-10'}},items:[{...run,candidates:[]}],has_more:false,saved:[],can_write:true,can_promote:true};
const stages=['brief','manufacturer','samples','economics','approval','production','receipt','launched'].map((key,i)=>({key,label:['Бриф','Производитель','Образцы','Экономика','Согласование','Производство','Приёмка','Продажи'][i]}));
function mount(component:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return render(<QueryClientProvider client={client}>{component}</QueryClientProvider>)}
beforeEach(()=>{nav.query='';nav.push.mockReset();vi.mocked(api).mockImplementation(async(url)=>{if(url.startsWith('/v2/discovery?'))return overview;if(url==='/v2/discovery/searches/r1')return run;throw Error('Unexpected request '+url)})});
afterEach(()=>{cleanup();vi.resetAllMocks()});
describe('research workspace',()=>{
 it('keeps manual research usable while external search is unconfigured and never starts a paid request on mount',async()=>{
  mount(<Research/>);await screen.findByRole('heading',{name:'Контроль поиска'});
  expect((screen.getByRole('button',{name:'Найти с ИИ'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Добавить источник'}));
  expect(await screen.findByRole('dialog',{name:'Добавить источник вручную'})).toBeTruthy();
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('shows failed extraction with sources, unknown facts and a comparison limited to five',async()=>{
  nav.query='research=r1';mount(<Research/>);await screen.findByRole('heading',{name:'Гранола под СТМ'});
  expect(screen.getByRole('alert').textContent).toContain('не прошёл проверку');
  expect(screen.getAllByText('Подтверждённых характеристик пока нет.')).toHaveLength(6);
  const boxes=screen.getAllByRole('checkbox',{name:'В сравнение'});for(const box of boxes.slice(0,5))fireEvent.click(box);
  expect((boxes[5] as HTMLInputElement).disabled).toBe(true);
  expect(screen.getByRole('table',{name:'Сравнение кандидатов · 5 из 5'})).toBeTruthy();
  expect(screen.getAllByText('Нужно уточнить').length).toBeGreaterThan(5);
 });
 it('requires an explanation before rejecting a candidate and keeps the observed version',async()=>{
  nav.query='research=r1';vi.mocked(api).mockImplementation(async(url,method)=>{if(method==='PATCH')return candidate(0);if(url.startsWith('/v2/discovery?'))return overview;return run});
  mount(<Research/>);fireEvent.click((await screen.findAllByRole('button',{name:'Оценить'}))[0]);
  fireEvent.change(screen.getByLabelText('Решение'),{target:{value:'rejected'}});
  const note=screen.getByLabelText('Комментарий или причина исключения') as HTMLTextAreaElement;expect(note.required).toBe(true);
  fireEvent.change(note,{target:{value:'Не выпускают нужный формат'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить решение'}));
  await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/discovery/candidates/c0','PATCH',{version:1,status:'rejected',notes:'Не выпускают нужный формат'}));
 });
 it('never fills unknown commercial terms with invented defaults when promoting a new supplier',async()=>{
  nav.query='research=r1';mount(<Research/>);fireEvent.click((await screen.findAllByRole('button',{name:'Добавить в поставщики'}))[0]);
  for(const name of ['Страна','Подтверждённый срок, дней','Минимальная партия, шт.','Кратность упаковки, шт.'])expect((screen.getByLabelText(name) as HTMLInputElement).value).toBe('');
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
});
describe('development workspace',()=>{
 it('shows the concrete stage blocker and links to existing operational modules',async()=>{
  const dossier={id:'d',title:'Новая гранола',owner:'Продакт',stage:'samples',revision:1,version:1,sku_id:'p',supplier_id:'s',candidate_id:null,order_id:null,supplier_name:'Фабрика',sku_name:'Гранола',specification:'ТЗ',due_on:null,budget:null,economics:[],blocker:'Нужен принятый образец',next_stage:'economics',can_advance:true,approval_current:false,sample_count:1,accepted_samples:0,quote_count:0,receipt_count:0,order_status:null,history:[],launched_on:null};
  vi.mocked(api).mockResolvedValue({items:[dossier],stages,has_more:false,can_write:true});mount(<Development/>);
  await screen.findByRole('heading',{name:'Новая гранола'});
  expect((screen.getByRole('button',{name:'Далее: Экономика'}) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByRole('link',{name:'Образцы ↗'}).getAttribute('href')).toBe('/products/samples?sku=p');
  expect(screen.getByRole('link',{name:'Запросы КП ↗'}).getAttribute('href')).toBe('/supply/rfq?sku=p');
 });
 it('routes research completion notifications directly to the saved result',()=>{
  expect(notificationHref({kind:'discovery.completed',object_ref:'r1'})).toBe('/products/discovery?research=r1');
 });
});
