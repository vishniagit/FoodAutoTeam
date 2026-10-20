import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {ProductDetails} from '../features/products/ProductDetails';
import type {Product} from '../features/products/types';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({permissions:['catalog.read','audit.read']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/products/ProductEditors',()=>({EditProduct:()=>null,BundleEditor:()=>null,OfferPackaging:()=>null}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product:Product={id:'a',name:'Товар А',code:'A',category:'Чай',ean:null,brand:'',status:'active',version:1,photo_url:null,is_bundle:false,units:0,returns:0,stock:null,stock_complete:false,days_stock:null,sales_complete:false,unit_factor_confirmed:true,updated_at:'2026-10-20T08:00:00Z',channels:{}};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><ProductDetails product={product}/></QueryClientProvider>)}
beforeEach(()=>{window.history.replaceState(null,'','/products/a/data');session.permissions=['catalog.read','audit.read'];vi.mocked(api).mockReset().mockImplementation(async path=>path.includes('/data?')?{components:[],provenance:[]}:[])});
it('loads marketplace links and history only when requested',async()=>{
 mount();await screen.findAllByText('Источник: Не указан');expect(vi.mocked(api).mock.calls.map(([p])=>p)).toEqual(['/v2/products/a/data?']);
 const channels=screen.getByText('Маркетплейсы',{exact:true}).closest('details')!;await act(async()=>{channels.open=true;fireEvent(channels,new Event('toggle'))});
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('/channels?'))).toBe(true));
 expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('/history?'))).toBe(false);
});
it('opens the destination of an existing history link and checks audit access',async()=>{
 window.history.replaceState(null,'','/products/a/data#history');mount();await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('/history?'))).toBe(true));
 expect(screen.getByText('История источников').closest('details')!.open).toBe(true);
});
it('does not render or request history without audit.read',async()=>{
 session.permissions=['catalog.read'];window.history.replaceState(null,'','/products/a/data#history');mount();await screen.findByText('Товар А');
 expect(screen.queryByText('История источников')).toBeNull();expect(vi.mocked(api).mock.calls.some(([p])=>p.includes('/history?'))).toBe(false);
});

it('opens a section from a same-page link after the page has mounted',async()=>{
 mount();await screen.findByText('Товар А');const anchor=document.createElement('a');anchor.href='/products/a/data#channels';anchor.textContent='Открыть маркетплейсы';document.body.appendChild(anchor);
 fireEvent.click(anchor);await waitFor(()=>expect(screen.getByText('Маркетплейсы',{exact:true}).closest('details')!.open).toBe(true));anchor.remove();
});
