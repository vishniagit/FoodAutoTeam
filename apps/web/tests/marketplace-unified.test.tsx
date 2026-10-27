import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {MarketplaceWorkspace} from '../features/marketplaces/MarketplaceWorkspace';
import {SupplyStock} from '../features/workspace/SupplyStock';
import {Integrations} from '../features/workspace/Integrations';
import {priceUnits} from '../features/sales/Prices';

const location=vi.hoisted(()=>({query:'provider=ym&from=2026-10-01&to=2026-10-24'}));
let data:unknown;
vi.mock('next/navigation',()=>({usePathname:()=>'/supply/stock',useSearchParams:()=>new URLSearchParams(location.query),useRouter:()=>({push:vi.fn(),replace:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'actor',tenant_id:'tenant',roles:['head'],permissions:['catalog.read','integrations.read','marketplace_reports.read','finance.read'],role_names:{head:'Руководитель'},demo:false})}));
vi.mock('@tanstack/react-query',()=>({useQuery:()=>({data,isPending:false,error:null,refetch:vi.fn()}),useQueryClient:()=>({invalidateQueries:vi.fn()}),useMutation:()=>({mutate:vi.fn(),isPending:false,error:null})}));

beforeEach(()=>{location.query='provider=ym&from=2026-10-01&to=2026-10-24';data={sources:[],missing:[],clusters:[],products:[],unknown_products:0}});

it.each(['wb','ozon','ym'])('uses the same stock screen and one marketplace selector for %s',provider=>{
 location.query='provider='+provider+'&from=2026-10-01&to=2026-10-24';
 render(<MarketplaceWorkspace kind="stocks"><SupplyStock/></MarketplaceWorkspace>);
 expect(screen.getByRole('heading',{name:'Остатки на складах площадок'})).toBeTruthy();
 expect(screen.getAllByRole('combobox',{name:'Площадка'})).toHaveLength(1);
 expect(screen.getByRole('combobox',{name:'Площадка'})).toHaveProperty('value',provider);
 expect(screen.getAllByRole('button',{name:'Период: 2026-10-01 — 2026-10-24'})).toHaveLength(1);
 expect(screen.getByText('Нет товаров по фильтру')).toBeTruthy();
});

it('keeps source details closed until requested',async()=>{
 data={kind:'orders',title:'Заказы',since:'2026-10-01',until:'2026-10-24',complete:true,sources:[],metrics:[],rows:[],columns:[],series:[],lines:[],groups:[],weekly:[],history_started_at:null,scope_note:null,filters:{shops:[],models:[],warehouses:[]}};
 render(<MarketplaceWorkspace kind="orders"><h1>Общая сводка</h1></MarketplaceWorkspace>);
 expect(screen.queryByRole('heading',{name:'Заказы'})).toBeNull();
 fireEvent.click(screen.getByText('Источники и подробности'));
 await waitFor(()=>expect(screen.getByRole('heading',{name:'Заказы'})).toBeTruthy());
});

it('gives all integration cards equivalent links to their shared sales view',()=>{
 data={items:[]};render(<Integrations/>);
 expect(screen.getAllByRole('link',{name:'Открыть продажи'}).map(link=>link.getAttribute('href'))).toEqual(['/sales?provider=wb','/sales?provider=ozon','/sales?provider=ym']);
 expect(screen.queryByRole('link',{name:'Открыть данные Яндекс Маркета'})).toBeNull();
});

it('does not treat an unverified Yandex sales count as zero',()=>{
 expect(priceUnits({provider:'ym',units:0})).toBe('—');
 expect(priceUnits({provider:'wb',units:0})).toBe('0');
 expect(priceUnits({provider:'ozon',units:4})).toBe('4');
});
