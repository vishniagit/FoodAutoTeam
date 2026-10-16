import {expect,it,vi} from 'vitest';
import {render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {api} from '../lib/api';
import {MorningBrief} from '../features/workspace/Brief';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const provider={provider:'wb',name:'WB',complete:true,usual_complete:true,revenue:'0',units:0,usual_revenue:'100',usual_units:10};
function mount(complete:boolean,usualComplete:boolean){
 vi.mocked(api).mockResolvedValue({day:'2026-10-12',attention:[],providers:[{...provider,complete,usual_complete:usualComplete}]});
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 return render(<QueryClientProvider client={client}><MorningBrief/></QueryClientProvider>);
}
it('does not present unloaded sales as a 100% fall',async()=>{
 const result=mount(false,true);
 await screen.findByText('Данные за день неполные');
 expect(result.container.querySelectorAll('.fat-delta')).toHaveLength(0);
 expect(screen.getByText('Сравнение появится после загрузки данных за день и прошлые недели.')).toBeTruthy();
});
it('requires a complete baseline before comparing sales',async()=>{
 const result=mount(true,false);
 await screen.findByText('сравнение пока недоступно');
 expect(result.container.querySelectorAll('.fat-delta')).toHaveLength(0);
 expect(screen.queryByText('Данные за день неполные')).toBeNull();
});
it('still displays a measured fall when both periods are complete',async()=>{
 const result=mount(true,true);
 await screen.findByText(/к обычному дню недели/);
 expect(result.container.querySelectorAll('.fat-down')).toHaveLength(2);
 expect(result.container.textContent).toContain('100 %');
});
