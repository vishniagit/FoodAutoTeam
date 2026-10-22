import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it} from 'vitest';
import {SignalGroup} from '../features/tasks/SignalGroup';

it('paginates a mass signal and searches all source rows, including unseen causes',()=>{
 render(<SignalGroup group={{title:'Разобрать продажи',week:'2026-10-19',items:Array.from({length:89},(_,i)=>({ref:String(i),label:'Synthetic item '+i+' · '+(i===88?'price increased':'stock out'),href:'/products/'+i+'/sales'}))}}/>);
 expect(screen.getAllByRole('listitem')).toHaveLength(15);
 fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));expect(screen.getAllByRole('listitem')).toHaveLength(30);
 fireEvent.change(screen.getByLabelText('Поиск в сводной задаче'),{target:{value:'price increased'}});expect(screen.getAllByRole('listitem')).toHaveLength(1);
 expect(screen.getByRole('link',{name:'Открыть данные'}).getAttribute('href')).toBe('/products/88/sales');
});
