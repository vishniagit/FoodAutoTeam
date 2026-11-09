import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {Skeleton} from '../ui';

afterEach(()=>vi.useRealTimers());
it('explains a slow load and allows retry without replacing the surrounding state',()=>{
 vi.useFakeTimers();const retry=vi.fn();
 render(<div><input aria-label="Поиск" defaultValue="кофе"/><Skeleton label="Загрузка структуры расходов" retry={retry}/></div>);
 expect(screen.getByRole('status').textContent).toContain('Загрузка структуры расходов');
 expect(screen.queryByRole('button',{name:'Повторить загрузку'})).toBeNull();
 act(()=>vi.advanceTimersByTime(8000));
 expect(screen.getByRole('status').textContent).toContain('данные ещё загружаются');
 fireEvent.click(screen.getByRole('button',{name:'Повторить загрузку'}));
 expect(retry).toHaveBeenCalledOnce();expect(screen.getByRole('textbox')).toHaveProperty('value','кофе');
});
