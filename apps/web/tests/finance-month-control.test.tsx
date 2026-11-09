import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {FinancePeriodControl} from '../features/finance/FinancePeriodControl';

vi.mock('next/navigation',()=>({usePathname:()=>'/finance/unit'}));

it('shows a localized month, keeps future months available and respects the unsaved-input guard',()=>{
 const guard=vi.fn(()=>false),view=render(<FinancePeriodControl month="2026-10" beforeNavigate={guard}/>);
 expect(screen.getByRole('button',{name:'Месяц: октябрь 2026 г.'})).toBeTruthy();
 const details=view.container.querySelector('details')!;details.open=true;
 fireEvent.change(screen.getByLabelText('Месяц P&L'),{target:{value:'2027-02'}});
 const link=screen.getByRole('link',{name:'Открыть месяц'});
 expect(link.getAttribute('href')).toBe('/finance/unit?month=2027-02');
 expect(fireEvent.click(link)).toBe(false);
 expect(guard).toHaveBeenCalledOnce();expect(details.open).toBe(true);
 fireEvent.keyDown(screen.getByLabelText('Месяц P&L'),{key:'Escape'});
 expect(details.open).toBe(false);
 expect(document.activeElement).toBe(screen.getByRole('button',{name:'Месяц: октябрь 2026 г.'}));
});

