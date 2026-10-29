import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {CostInput} from '../features/finance/Finance';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
function mount(value:string|null){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});const view=render(<QueryClientProvider client={client}><CostInput id="p1" version={3} value={value}/></QueryClientProvider>);
 return {client,rerender:(next:string|null,version=4)=>view.rerender(<QueryClientProvider client={client}><CostInput id="p1" version={version} value={next}/></QueryClientProvider>)};}
const field=()=>screen.getByLabelText('Себестоимость за штуку') as HTMLInputElement;
beforeEach(()=>{request.mockReset()});

it('takes a newer server value while the field is not being edited',()=>{const {rerender}=mount('120.00');expect(field().value).toBe('120');rerender('135.50');expect(field().value).toBe('135.5');});

it('keeps what is being typed when the server value changes underneath',()=>{const {rerender}=mount('120.00');fireEvent.focus(field());fireEvent.change(field(),{target:{value:'140'}});rerender('135.50');expect(field().value).toBe('140');});

it('on a version conflict shows the current value and says why',async()=>{request.mockRejectedValue(Object.assign(new Error('Версия изменилась'),{status:409}));const {client}=mount('120.00');const spy=vi.spyOn(client,'invalidateQueries');
 fireEvent.focus(field());fireEvent.change(field(),{target:{value:'150'}});fireEvent.blur(field());
 expect((await screen.findByRole('alert')).textContent).toContain('Себестоимость уже изменили');
 await waitFor(()=>expect(field().value).toBe('120'));expect(spy).toHaveBeenCalledWith({queryKey:['finance-overview']});});

it('keeps the typed number after another error so it can be saved again',async()=>{request.mockRejectedValue(Object.assign(new Error('Сервер не ответил'),{status:503}));mount('120.00');
 fireEvent.focus(field());fireEvent.change(field(),{target:{value:'150'}});fireEvent.blur(field());
 expect((await screen.findByRole('alert')).textContent).toContain('Сервер не ответил');expect(field().value).toBe('150');});
