import {beforeEach,expect,it,vi} from 'vitest';
import {render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {TodayMetrics} from '../features/workspace/TodayMetrics';
import type {Day} from '../features/workspace/MyDay';
import {api} from '../lib/api';
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['marketplace_reports.read','sales.read','catalog.read','finance.read','procurement.read']})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const day:Day={tasks:[],signals:[],decisions:[],approvals:[],integrations:[],kpis:[{label:'Заканчиваются',value:'9',href:'/supply'}],generated_at:'2026-10-20T08:00:00Z'};
function mount(complete:boolean,previousComplete:boolean){
 vi.mocked(api).mockImplementation(async(path)=>{
  if(path.startsWith('/v2/sales/overview'))return {complete,previous_complete:previousComplete,total:{current:{net:'0'},previous:{net:'100'}},daily:[{day:'2026-10-19',wb:'0'},{day:'2026-10-20',wb:'0'}]};
  if(path.startsWith('/v2/sales/funnel'))return {connected:true,period:{now:{start:'2026-10-12',end:'2026-10-18'},before:{start:'2026-10-05',end:'2026-10-11'}},totals:{now:{orderCount:42},before:{orderCount:21}}};
  return {total:{revenue:'1000',profit:null,complete:false}};
 });
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><TodayMetrics day={day}/></QueryClientProvider>);
}
beforeEach(()=>{vi.mocked(api).mockReset();});
it('keeps incomplete sales free of invented declines and charts',async()=>{
 const view=mount(false,true);await screen.findByText('Данные загружены не полностью');
 const revenue=screen.getByText('Выручка за 30 дней').closest('a')!;
 expect(within(revenue).queryByText(/к прошлому периоду/)).toBeNull();
 expect(view.container.querySelector('[aria-label="Динамика: Выручка за 30 дней"]')).toBeNull();
});
it('uses the measured daily series and decline only with both periods complete',async()=>{
 const view=mount(true,true);await screen.findByText('-100 % к прошлому периоду');
 expect(view.container.querySelector('[aria-label="Динамика: Выручка за 30 дней"]')).toBeTruthy();
});
it('labels WB orders with their actual week and leaves unknown margin unfilled',async()=>{
 mount(true,true);await screen.findByText('42');
 expect(screen.getByText('Последняя полная неделя WB')).toBeTruthy();
 const margin=screen.getByText('Маржа за 30 дней').closest('a')!;
 expect(within(margin).getByText('—')).toBeTruthy();
 expect(within(margin).queryByText('0 %')).toBeNull();
 expect(screen.getByText('Риск нехватки товара').closest('a')!.textContent).toContain('9');
});
