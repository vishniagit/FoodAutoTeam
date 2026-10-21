import {type ReactNode} from 'react';
import {cleanup,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {codexPageRoutes,claudePageRoutes,redirectPageRoutes,renamedPageRoutes} from './page-name-ownership';
import {routes} from '../lib/nav';
import {serviceTools} from '../lib/retainedTools';
import {RetainedTool} from '../features/workspace/RetainedTool';
const state=vi.hoisted(()=>({path:'/',query:''}));
vi.mock('next/navigation',()=>({usePathname:()=>state.path,useSearchParams:()=>new URLSearchParams(state.query),useRouter:()=>({push:vi.fn(),replace:vi.fn(),refresh:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'actor',tenant_id:'tenant',roles:['head','admin'],permissions:[...routes.flatMap(route=>route.permission?[route.permission]:[]),...serviceTools.flatMap(tool=>tool.permission?[tool.permission]:[])],role_names:{head:'Руководитель'},demo:false})}));
vi.mock('../lib/api',()=>({api:vi.fn(()=>new Promise(()=>{}))}));
vi.mock('@tanstack/react-query',()=>({useQuery:()=>({data:undefined,isPending:true,isFetching:true,isSuccess:false,isError:false,error:null,refetch:vi.fn()}),useQueryClient:()=>({invalidateQueries:vi.fn(),getQueryData:vi.fn(),setQueryData:vi.fn()}),useMutation:()=>({mutate:vi.fn(),mutateAsync:vi.fn(),isPending:false,error:null,isSuccess:false,reset:vi.fn()})}));
const pages=import.meta.glob('../app/**/page.tsx');
beforeEach(()=>{localStorage.clear();sessionStorage.clear()});
afterEach(cleanup);
it.each([...codexPageRoutes,...renamedPageRoutes])('$href renders its actual route without the shell title override',async route=>{
 [state.path,state.query='']=route.href.split('?');window.history.replaceState(null,'',route.href);
 const load=pages['../app/(workspace)'+(state.path==='/'?'':state.path)+'/page.tsx'];expect(load,route.href).toBeTruthy();
 const routePage=await load() as {default:(props:{searchParams:Promise<object>;params:Promise<object>})=>ReactNode|Promise<ReactNode>};
 render(await routePage.default({searchParams:Promise.resolve(Object.fromEntries(new URLSearchParams(state.query))),params:Promise.resolve({})}));
 const heading=await screen.findByRole('heading',{level:1});expect(screen.getAllByRole('heading',{level:1})).toHaveLength(1);expect(heading.textContent).toBe(route.href==='/'?'Сегодня':route.label);
});
it.each(serviceTools)('$href renders its real retained tool frame with the registered name',tool=>{
 render(<RetainedTool id={tool.id}/>);expect(screen.getAllByRole('heading',{level:1})).toHaveLength(1);expect(screen.getByRole('heading',{level:1}).textContent).toBe(tool.label);
});
it('classifies every registered route for real-screen coverage',()=>{expect(new Set([...codexPageRoutes,...claudePageRoutes,...redirectPageRoutes]).size).toBe(routes.length);expect(claudePageRoutes.every(route=>/^\/(sales|supply|finance|team|settings)(\/|$)/.test(route.href))).toBe(true)});
