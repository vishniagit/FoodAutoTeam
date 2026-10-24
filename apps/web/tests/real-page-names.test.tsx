import {type ComponentType} from 'react';
import {render,screen} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {ProductRegistry} from '../features/products/ProductRegistry';
import {Unmatched} from '../features/products/Unmatched';
import {Specs} from '../features/products/Specs';
import {Attributes} from '../features/products/Attributes';
import {TaskCalendar} from '../features/tasks/TaskCalendar';
import {Recurring} from '../features/tasks/Recurring';
import {Templates} from '../features/tasks/Templates';
import {BusinessCalendar} from '../features/settings/Calendar';
import {Operations} from '../features/discovery/Operations';
import {Autopilot} from '../features/autopilot/Autopilot';
import {routes} from '../lib/nav';
const state=vi.hoisted(()=>({path:'/products'}));
vi.mock('next/navigation',()=>({usePathname:()=>state.path,useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn(),replace:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'actor',tenant_id:'tenant',roles:['head'],permissions:routes.flatMap(route=>route.permission?[route.permission]:[]),role_names:{head:'Руководитель'},demo:false})}));
vi.mock('@tanstack/react-query',()=>({useQuery:({queryKey,enabled}:{queryKey:unknown[];enabled?:boolean})=>{const key=queryKey[0]==='autopilot'?queryKey.slice(0,2).join(':'):String(queryKey[0]);if(enabled===false)return {data:undefined,isPending:true};if(!(key in fixtures))throw new Error('Add real-page fixture: '+key);return {data:fixtures[key],isPending:false,isFetching:false,isSuccess:true,isError:false,error:null,refetch:vi.fn()}},useQueryClient:()=>({invalidateQueries:vi.fn()}),useMutation:()=>({mutate:vi.fn(),mutateAsync:vi.fn(),isPending:false,error:null,isSuccess:false})}));
const pagination={offset:0,limit:25,total:0,has_more:false};
const fixtures:Record<string,unknown>={
 products:{items:[],total:0},'products-attention':{total:0,kinds:[]},unmatched:{items:[],has_more:false},specs:{items:[],summary:{empty:0,partial:0,unconfirmed:0,complete:0},allergens:[],can:{write:false}},attributes:{items:[],summary:{empty:0,filled:0,stale:0},keys:[],sources:[]},'tasks-v2':{items:[],total:0,more:false},'task-schedules':{items:[],can_write:false},'task-templates':{rows:[]},'business-calendar':{version:1,timezone:'Europe/Moscow',workweek:[0,1,2,3,4],start_minute:540,end_minute:1080,overrides:[]},lifecycle:{as_of:'2026-10-20T00:00:00Z',groups:[],items:[],total:0,page_total:0,policy:{version:1,rules:{},can_configure:false,last_run_at:null,last_result:{}}},'autopilot:status':{control:{paused:false,version:1},policies:[],counts:{},capabilities:[],can_configure:false,shadow_days:7},'autopilot:readiness':{items:[],pagination},'autopilot:actions':{items:[],pagination},
};
const cases:{path:string;title:string;Component:ComponentType}[]=[
 {path:'/products',title:'Товары',Component:ProductRegistry},{path:'/products/quality',title:'Сопоставление с площадками',Component:Unmatched},{path:'/products/specs',title:'Пищевая информация',Component:Specs},{path:'/products/attributes',title:'Особенности товара',Component:Attributes},{path:'/tasks/calendar',title:'Календарь',Component:TaskCalendar},{path:'/tasks/recurring',title:'Повторяющиеся',Component:Recurring},{path:'/tasks/templates',title:'Шаблоны',Component:Templates},{path:'/settings/calendar',title:'Рабочий график',Component:BusinessCalendar},{path:'/operations',title:'Контроль отклонений',Component:Operations},{path:'/operations/autopilot',title:'Автопилот',Component:Autopilot},
];
beforeEach(()=>{localStorage.clear()});
// Render real data states without the shell's title override: source headers must be correct too.
it.each(cases)('$path renders one real H1 matching its navigation entry',({path,title,Component})=>{
 state.path=path;render(<Component/>);expect(routes.find(route=>route.href===path)?.label).toBe(title);expect(screen.getAllByRole('heading',{level:1})).toHaveLength(1);expect(screen.getByRole('heading',{level:1}).textContent).toBe(title);if(path==='/operations'){expect(document.querySelectorAll('[data-ui=empty-state]')).toHaveLength(1);expect(document.querySelector('[data-ui=kpi-row]')).toBeNull();expect(screen.getByRole('link',{name:'Открыть подключения'}).getAttribute('href')).toBe('/settings/integrations');}
});
