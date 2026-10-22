import {fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {FinanceMonthPicker} from '../features/finance/FinanceMonthPicker';
const navigation=vi.hoisted(()=>({query:'',push:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/finance',useRouter:()=>({push:navigation.push}),useSearchParams:()=>new URLSearchParams(navigation.query)}));
beforeEach(()=>{navigation.query='';navigation.push.mockReset()});
it('does not mark a partial month as a selected full month',()=>{
 navigation.query='from=2026-10-01&to=2026-10-22';render(<FinanceMonthPicker/>);
 expect((screen.getByLabelText('Полный месяц расчёта') as HTMLInputElement).value).toBe('');
});
it('keeps the selected full month and preserves other filters when choosing a leap February',()=>{
 navigation.query='from=2026-10-01&to=2026-10-31&sku=synthetic';render(<FinanceMonthPicker/>);
 const input=screen.getByLabelText('Полный месяц расчёта') as HTMLInputElement;expect(input.value).toBe('2026-10');
 fireEvent.change(input,{target:{value:'2024-02'}});
 expect(navigation.push).toHaveBeenCalledWith('/finance?from=2024-02-01&to=2024-02-29&sku=synthetic&period=month',{scroll:false});
});
