import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Operations} from '../features/discovery/Operations';
import {B2B} from '../features/discovery/B2B';
import {api} from '../lib/api';
const nav=vi.hoisted(()=>({q:'',push:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(nav.q),useRouter:()=>({push:nav.push})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],role_names:{head:'Руководитель',buyer:'Закупщик'},permissions:['tasks.read','crm.read']})}));
const report={as_of:'2026-10-18T10:00:00Z',groups:[{code:'orders',title:'Закупки',check:'Поставка просрочена',count:1,source_count:1,mode:'observe',days:0,href:'/supply/orders'},{code:'documents',title:'Качество',check:'Документ скоро истекает',count:0,source_count:0,mode:'domain',days:30,href:'/products/documents'}],items:[{id:'o',rule:'orders',title:'Поставка просрочена',label:'Заказ гранолы',role:'buyer',href:'/supply/orders/o',action:'Уточнить срок',due_on:'2026-10-12',updated_at:'2026-10-12T10:00:00Z'}],total:1,page_total:null,policy:{version:0,rules:{orders:{mode:'observe',days:0}},can_configure:true,last_run_at:null,last_result:{}}};
const row={id:'b',deal_id:'d',sku_id:'s',dossier_id:'p',stage:'sample',due_on:'2026-10-20',next_step:'Отправить образец',version:4,deal:'Тестовый листинг',deal_stage:'new',product:'Гранола',customer:'Кофейни',can_write:true};
const stages=['sample','terms','listing','first_order','repeat','complete'].map((key,i)=>({key,label:['Образец','Условия','Листинг','Первый заказ','Повторный заказ','Повтор подтверждён'][i]}));
function mount(element:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{element}</QueryClientProvider>)}
beforeEach(()=>{nav.q='';nav.push.mockReset();vi.mocked(api).mockImplementation(async url=>{if(url.startsWith('/v2/lifecycle?'))return report;if(url.startsWith('/v2/b2b?'))return {items:[row],total:1,can_write:true,stages};throw Error('Unexpected '+url)})});
afterEach(()=>{cleanup();vi.resetAllMocks()});
describe('operations centre',()=>{
 it('shows source gaps, responsible role and an exact working link without mutation on mount',async()=>{
  mount(<Operations/>);await screen.findByText('Требуют внимания');expect(screen.getByText('Требуют внимания').closest('article')?.querySelector('[data-ui=metric-value]')?.textContent).toBe('1');
  expect(screen.getByText(/^Нет исходных записей:/)).toBeTruthy();
  expect(screen.queryByLabelText('Документ скоро истекает')).toBeNull();
  expect(screen.getByText('Закупщик')).toBeTruthy();expect(screen.getByText('Срок: 12 окт.')).toBeTruthy();expect(screen.getByText(/Источник обновлён:/).textContent).not.toMatch(/\d{2}:\d{2}:\d{2}/);
  expect(screen.getByRole('link',{name:'Открыть заказ'}).getAttribute('href')).toBe('/supply/orders/o');
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Автоматизация внутренних задач'}));expect((screen.getByRole('button',{name:'Проверить сейчас'}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('filters directions through chips without a native overview selector',async()=>{mount(<Operations/>);await screen.findByText('Заказ гранолы');fireEvent.click(screen.getByRole('button',{name:/Закупки/}));await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([url])=>url.includes('rule=orders'))).toBe(true));expect((await screen.findByRole('button',{name:/Закупки/})).getAttribute('aria-pressed')).toBe('true');expect(screen.queryByRole('combobox')).toBeNull();});
 it('keeps policy edits and original version when another administrator saved first',async()=>{
  vi.mocked(api).mockImplementation(async (url,method)=>{if(method==='PUT')throw Object.assign(Error('Объект изменился'),{status:409});return report});
  mount(<Operations/>);await screen.findByText(/^Нет исходных записей:/);
  fireEvent.click(screen.getByRole('button',{name:'Автоматизация внутренних задач'}));
  fireEvent.change(screen.getByLabelText('Поставка просрочена'),{target:{value:'active'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить режимы'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([,method])=>method==='PUT')).toBe(true));
  expect((screen.getByLabelText('Поставка просрочена') as HTMLSelectElement).value).toBe('active');
  expect(vi.mocked(api).mock.calls.find(([,m])=>m==='PUT')?.[2]).toMatchObject({version:0,rules:{orders:{mode:'active'}}});
 });
 it('retrieves only current accessible knowledge and keeps exact source excerpts',async()=>{
  vi.mocked(api).mockImplementation(async url=>url.startsWith('/knowledge/search?')?{results:[{document_id:'doc',version_id:'v',document_title:'Приёмка',section_title:'Образцы',revision:3,source_ref:'Регламент 12',excerpt:{text:'Проверить состав и упаковку.'}}]}:report);
  mount(<Operations/>);await screen.findByText(/^Нет исходных записей:/);
  fireEvent.change(screen.getByLabelText('Вопрос или тема'),{target:{value:'Приёмка образцов'}});fireEvent.click(screen.getByRole('button',{name:'Найти регламент'}));
  expect(await screen.findByText('Проверить состав и упаковку.')).toBeTruthy();
  expect(screen.getByRole('link',{name:'Открыть регламент'}).getAttribute('href')).toBe('/team/knowledge?doc=doc');
  expect(vi.mocked(api).mock.calls.find(([u])=>u.startsWith('/knowledge/search?'))?.[0]).toContain('include_stale=false');
 });
});
describe('B2B launches',()=>{
 it('keeps the chosen deal visible and valid after paging the bounded selector',async()=>{
  vi.mocked(api).mockImplementation(async url=>{
   if(url.startsWith('/v2/b2b/deal-options?'))return {items:url.includes('offset=10')?[{id:'other',title:'Другая сделка'}]:[{id:'selected',title:'Выбранный листинг'}],has_more:!url.includes('offset=10')};
   if(url.startsWith('/v2/b2b?'))return {items:[],total:0,can_write:true,stages};throw Error(url)
  });
  mount(<B2B/>);await screen.findByRole('button',{name:'Связать товар со сделкой'});
  fireEvent.click(screen.getByRole('button',{name:'Связать товар со сделкой'}));await screen.findByRole('option',{name:'Выбранный листинг'});
  fireEvent.change(screen.getByRole('combobox',{name:'Сделка'}),{target:{value:'selected'}});
  fireEvent.click(screen.getByRole('button',{name:'Следующие сделки'}));await screen.findByRole('option',{name:'Другая сделка'});
  const selector=screen.getByRole('combobox',{name:'Сделка'}) as HTMLSelectElement;
  expect(selector.value).toBe('selected');expect(selector.checkValidity()).toBe(true);
  expect(screen.getByRole('option',{name:'Выбранный листинг'})).toBeTruthy();
 });
 it('requires source evidence and preserves observed version on a stage decision',async()=>{
  vi.mocked(api).mockImplementation(async (url,method)=>{if(method==='POST')return {...row,version:5};if(url.startsWith('/v2/b2b?'))return {items:[row],total:1,can_write:true,stages};throw Error(url)});
  mount(<B2B/>);await screen.findByRole('heading',{name:'Гранола'});fireEvent.click(screen.getByRole('button',{name:'Зафиксировать результат'}));
  expect((screen.getByLabelText('Основание результата') as HTMLInputElement).required).toBe(true);
  fireEvent.change(screen.getByLabelText('Основание результата'),{target:{value:'Протокол 12'}});fireEvent.change(screen.getByLabelText('Что подтверждено'),{target:{value:'Образец принят'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить результат'}));
  await waitFor(()=>expect(nav.push).toHaveBeenCalledWith('/sales/b2b?track=b'));
  expect(vi.mocked(api).mock.calls.find(([,m])=>m==='POST')?.[2]).toMatchObject({version:4,action:'advance',source_ref:'Протокол 12',note:'Образец принят'});
 });
 it('distinguishes awaiting repeat from a confirmed repeat and blocks lost deals',async()=>{
  vi.mocked(api).mockResolvedValue({items:[{...row,stage:'repeat',deal_stage:'lost'}],total:1,can_write:true,stages});
  mount(<B2B/>);await screen.findByRole('heading',{name:'Гранола'});
  expect(screen.getByText('Сделка проиграна. Верните её в работу в CRM, чтобы продолжить запуск.')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Зафиксировать результат'})).toBeNull();
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
});
