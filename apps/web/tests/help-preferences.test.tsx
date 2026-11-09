import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ContextHelp,HelpScope} from '../ui/ContextHelp';
import {HelpSettings} from '../ui/HelpPreferences';
import {HOVER_HELP_KEY} from '../lib/helpPreferences';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
beforeEach(()=>{vi.useFakeTimers();vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue({items:[]})});
afterEach(()=>{vi.useRealTimers()});
it.each(['on','off',null])('ignores the retired hover preference %s and explains the explicit interaction',async value=>{
 if(value)localStorage.setItem(HOVER_HELP_KEY,value);else localStorage.removeItem(HOVER_HELP_KEY);
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><HelpSettings/><HelpScope><div data-testid="metric"><ContextHelp help={{id:'finance-finance.0f20fe39'}}/></div></HelpScope></QueryClientProvider>);
 expect(screen.queryByRole('checkbox',{name:'Подсказки при наведении'})).toBeNull();expect(screen.getByText(/Пояснения открываются по нажатию/)).toBeTruthy();
 const trigger=screen.getByRole('button',{name:'Пояснение: Валовая прибыль'});fireEvent.pointerEnter(screen.getByTestId('metric'));fireEvent.focus(trigger);fireEvent.keyDown(window,{key:'h',code:'KeyH',ctrlKey:true,altKey:true});
 await act(async()=>{await vi.advanceTimersByTimeAsync(1500)});expect(screen.queryByRole('dialog')).toBeNull();expect(api).not.toHaveBeenCalled();
 await act(async()=>{fireEvent.click(trigger);await vi.advanceTimersByTimeAsync(0)});expect(screen.getByRole('dialog')).toBeTruthy();
});
