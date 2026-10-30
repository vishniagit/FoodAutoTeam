import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {TodayMetrics,type TodayReport} from '../features/workspace/TodayMetrics';
import {Sparkline} from '../ui';
import type {Day} from '../features/workspace/MyDay';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({permissions:['marketplace_reports.read','sales.read','catalog.read','finance.read','procurement.read']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const day:Day={tasks:[],signals:[],decisions:[],approvals:[],integrations:[],kpis:[{label:'Заканчиваются',value:'9',href:'/supply'}],generated_at:'2026-10-20T00:30:00Z'};
const points=[{day:'2026-10-18',value:'10'},{day:'2026-10-19',value:'20'}];
function report():TodayReport{return {since:'2026-09-20',until:'2026-10-19',revenue:{value:'0',delta:null,complete:false,daily:points.map(p=>({...p,value:null}))},orders:{value:42,delta:'100',complete:true,daily:points,providers:['wb','ozon']},stock:{previous:null,daily:points.map(p=>({...p,value:null}))},margin:{value:null,delta:null,daily:points.map(p=>({...p,value:null})),gaps:[]}}}
function mount(data=report()){
 vi.mocked(api).mockResolvedValue(data);
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><TodayMetrics day={day}/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset();session.permissions=['marketplace_reports.read','sales.read','catalog.read','finance.read','procurement.read']});
it('keeps incomplete sales free of invented declines and charts',async()=>{
 const view=mount();await screen.findByText(/неполные данные/);
 const revenue=screen.getByText('Выручка').closest('article')!;
 expect(within(revenue).queryByText(/к прошлому периоду/)).toBeNull();
 expect(view.container.querySelector('[aria-label="Динамика: Выручка"]')).toBeNull();
});
it('uses a measured daily series and the equal previous period',async()=>{
 const data=report();data.revenue={value:'0',delta:'-100',complete:true,daily:points.map(p=>({...p,value:'0'}))};
 const view=mount(data);await screen.findByText('−100 % к прошлому периоду');
 expect(view.container.querySelector('[aria-label="Динамика: Выручка"]')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.map(([path])=>path)).toEqual(['/v2/me/metrics?until=2026-10-19']);
 expect(screen.getByText('Выручка').closest('a')?.getAttribute('href')).toBe('/sales?from=2026-09-20&to=2026-10-19');
});
it('shows orders for 30 complete Moscow days and leaves unknown margin unfilled',async()=>{
 mount();await screen.findByText('42');
 expect(screen.getByText(/Единицы в заказах, без отмен/)).toBeTruthy();
 expect(screen.queryByText('Последняя полная неделя WB')).toBeNull();
 const margin=screen.getByText('Маржа').closest('article')!;
 expect(within(margin).getByText('—')).toBeTruthy();
 expect(within(margin).queryByText('0 %')).toBeNull();
 expect(screen.getByText('Риск нехватки товара').closest('article')!.textContent).toContain('9');
});
it('compares weighted margin and stock only when both values are known',async()=>{
 const data=report();data.margin={value:'25',delta:'5.5',daily:points,gaps:[]};data.stock={previous:12,daily:points};mount(data);
 await screen.findByText('+5,5 п. п. к прошлому периоду');expect(screen.getByText('−3 к началу периода')).toBeTruthy();
});
it('shows known margin without inventing a comparison or complete daily series',async()=>{
 const data=report();data.margin={...data.margin!,known:'12.3',cost_coverage:'98',cost_missing_count:1,cost_missing_revenue_share:'1.5'};
 mount(data);await screen.findByText('Неполная · 1 без себестоимости');
 const tile=screen.getByText('Маржа').closest('article')!;
 expect(tile.textContent).toContain('12,3');expect(tile.textContent).toContain('1,5 % выручки');
 expect(within(tile).queryByText(/к прошлому периоду/)).toBeNull();
});
it('does not expose financial tiles to a role without financial reads',async()=>{
 session.permissions=['catalog.read'];mount();await screen.findByText('9');
 expect(screen.queryByText('Выручка')).toBeNull();expect(screen.queryByText('Маржа')).toBeNull();expect(screen.queryByText('Заказано')).toBeNull();
});
it('keeps missing days as gaps in a sparkline instead of joining or filling them',()=>{
 const {container}=render(<Sparkline label="История" values={[2,3,null,8,9]}/>);
 const lines=container.querySelectorAll('polyline');expect(lines).toHaveLength(2);
 expect(lines[0].getAttribute('points')).toMatch(/^0,/);expect(lines[1].getAttribute('points')).toMatch(/^90,/);
});

it.each([404,501])('shows a neutral deployment message for an unavailable metrics API (%s)',async status=>{
 vi.mocked(api).mockRejectedValue(Object.assign(new Error('Ошибка запроса'),{status}));const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={client}><TodayMetrics day={day}/></QueryClientProvider>);await screen.findByText('Показатели появятся после обновления сервера');
 expect(screen.queryByRole('button',{name:'Повторить'})).toBeNull();expect(screen.queryByText('Не удалось загрузить показатель')).toBeNull();expect(vi.mocked(api)).toHaveBeenCalledTimes(1);
});
it('shows a skeleton instead of a dash while the report loads and a muted dash for incomplete orders',async()=>{
 let resolve:(value:TodayReport)=>void=()=>{};vi.mocked(api).mockReturnValue(new Promise(done=>{resolve=done}));
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><TodayMetrics day={day}/></QueryClientProvider>);
 const revenue=screen.getByText('Выручка').closest('article')!;
 expect(within(revenue).getByRole('img',{name:'Загружается'})).toBeTruthy();expect(within(revenue).queryByText('—')).toBeNull();expect(screen.queryByText(/загружается/)).toBeNull();
 const data=report();data.orders={value:null,delta:null,complete:false,daily:points,providers:[]};resolve(data);
 await screen.findByText('Неполная история заказов');
 expect(within(screen.getByText('Заказано').closest('article')!).getByText('—')).toBeTruthy();
 expect(screen.queryAllByRole('img',{name:'Загружается'})).toHaveLength(0);
});
