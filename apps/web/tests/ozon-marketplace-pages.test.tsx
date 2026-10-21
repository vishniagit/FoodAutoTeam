import {fireEvent,render,screen,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {Questions} from '../features/sales/Questions';
import {SalesFunnel} from '../features/sales/Funnel';
import {Promos} from '../features/sales/Promos';
import {useQuery} from '@tanstack/react-query';

vi.mock('next/navigation',()=>({usePathname:()=>'/sales/reviews/questions',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({id:'actor',tenant_id:'tenant',roles:['head'],permissions:['reviews.read'],role_names:{head:'Руководитель'},demo:false})}));
vi.mock('@tanstack/react-query',()=>({useQuery:vi.fn(({queryKey}:{queryKey:unknown[]})=>({data:queryKey[0]==='sales-questions'?data:queryKey[0]==='sales-funnel'?{connected:true,items:[],sources:data.sources}:queryKey[0]==='sales-promos'?promos:undefined,isPending:!['sales-questions','sales-funnel','sales-promos'].includes(String(queryKey[0])),error:null,refetch:vi.fn()}))}));
const base={created_at:'2026-10-21T10:00:00Z',day:'2026-10-21',hours:2,status:'waiting',answer:null,nm_id:'456',sku_id:null,name:'Товар',code:'',photo_url:null,topics:[],suggestion:null,missing:[]};
const data={sources:[{provider:'ozon',name:'Ozon',enabled:false,updated_at:null,limitation:'Ozon не подключён: нужна подписка Premium Plus.'}],waiting:[{...base,id:'wb:q',text:'WB question',channel:'WB',cabinet_url:'https://seller.wildberries.ru/feedback-and-questions/questions',url:'https://www.wildberries.ru/catalog/123/detail.aspx'},{...base,id:'ozon:q',text:'Ozon question',channel:'Ozon',cabinet_url:'https://seller.ozon.ru/',url:'https://www.ozon.ru/product/456/'}],answered:[],enabled:true,updated_at:null,limitation:'',summary:{waiting:2,over_day:0,drafted:0,topics:[]},history:{days:90,questions:2,answered:0,median_hours:null,late:0,topics:[],products:[]}};
const promos={sources:[],items:[{id:'1',key:'ozon:1',channel:'Ozon',cabinet_url:'https://seller.ozon.ru/',out_label:'Доступно для акции',name:'Test promotion',description:'',advantages:[],start:'2026-10-01T00:00:00Z',end:'2026-12-01T00:00:00Z',status:'now',auto:false,in_total:4,in_stock:null,out_total:10,out_stock:null,participation:null,excluded:0,ranging:[]}],enabled:true,updated_at:null,limitation:'',summary:{now:1,soon:0,in_now:4,thin:0}};

it('keeps each question attached to its own platform and cabinet',()=>{
 render(<Questions/>);
 const ozon=screen.getByText('Ozon question').closest('li')!;
 fireEvent.click(within(ozon).getByText('Подготовить ответ'));
 expect(within(ozon).getByRole('link',{name:'Ответить в кабинете Ozon'}).getAttribute('href')).toBe('https://seller.ozon.ru/');
 expect(within(ozon).getByRole('link',{name:'Ozon 456 ↗'}).getAttribute('href')).toBe('https://www.ozon.ru/product/456/');
 expect(screen.getByText('Ozon не подключён: нужна подписка Premium Plus.')).toBeTruthy();
 expect(screen.getByRole('button',{name:'Обработанные'})).toBeTruthy();
});

it('selects the Ozon funnel without displaying invented zero metrics',()=>{
 render(<SalesFunnel/>);
 fireEvent.change(screen.getByRole('combobox',{name:'Площадка'}),{target:{value:'ozon'}});
 expect(useQuery).toHaveBeenCalledWith(expect.objectContaining({queryKey:['sales-funnel','ozon']}));
 expect(screen.getByText('Ozon не подключён: нужна подписка Premium Plus.')).toBeTruthy();
 expect(screen.getByText('Воронка ещё не загружена')).toBeTruthy();
 expect(document.querySelector('[data-ui="kpi-row"]')).toBeNull();
});

it('shows Ozon eligibility without turning missing stock counts into zero',()=>{
 render(<Promos/>);
 const card=screen.getByText('Test promotion').closest('li')!;
 expect(within(card).getByText('Доступно для акции')).toBeTruthy();
 expect(within(card).queryByText(/с остатком/)).toBeNull();
 expect(within(card).getByRole('link',{name:'Кабинет Ozon'}).getAttribute('href')).toBe('https://seller.ozon.ru/');
});
