import {expect,it} from 'vitest';
import {fireEvent,render,screen} from '@testing-library/react';
import {DayTasks,NearestTasks} from '../features/workspace/DayTasks';
it('shows undated tasks last without overdue marks and excludes them from the urgent filter',()=>{
 const items=[{id:'none',title:'План без даты',due_at:null,status:'open',source:'manual'},{id:'late',title:'Срочная проверка',due_at:'2000-01-01T00:00:00Z',status:'open',source:'manual'}];
 render(<DayTasks title="Мои задачи" storageKey="test:day:null" items={items}/>);
 expect(screen.getAllByRole('listitem').map(row=>row.textContent)).toEqual([expect.stringContaining('Срочная проверка'),expect.stringContaining('План без даты')]);
 const row=screen.getByText('План без даты').closest('li')!;
 expect(row.textContent).toContain('Без срока');expect(row.getAttribute('data-overdue')).toBe('false');
 fireEvent.click(screen.getByRole('button',{name:'До конца дня · 1'}));expect(screen.queryByText('План без даты')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Все · 2'}));expect(screen.getByText('План без даты')).toBeTruthy();
});
it('selects five dated tasks before an undated task in the nearest list',()=>{
 const items=[{id:'none',title:'План без даты',due_at:null,status:'open',source:'manual'},...Array.from({length:5},(_,i)=>({id:String(i),title:'Задача '+i,due_at:'2099-01-01T12:00:00Z',status:'open',source:'manual'}))];
 const view=render(<NearestTasks items={items} pending={false} error={null} retry={()=>{}} canCreate/>);
 expect(screen.queryByText('План без даты')).toBeNull();
 view.rerender(<NearestTasks items={items.slice(0,2)} pending={false} error={null} retry={()=>{}} canCreate/>);
 expect(screen.getByText('Без срока').getAttribute('datetime')).toBeNull();
});
it('shows the missing-team action instead of an empty personal queue',()=>{
 render(<NearestTasks items={[]} pending={false} error={null} retry={()=>undefined} canCreate teamMissing unassigned={60}/>);
 expect(screen.getByText('Задачи не назначены: добавьте команду. Без исполнителя: 60.')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Настроить команду и роли'}).getAttribute('href')).toBe('/team/people?setup=1');
 expect(screen.queryByText('У вас нет назначенных открытых задач.')).toBeNull();
});
it('filters tasks due by the end of today and returns to the full queue',()=>{
 const yesterday=new Date();yesterday.setDate(yesterday.getDate()-1);const later=new Date();later.setDate(later.getDate()+7);
 render(<DayTasks title="Мои задачи" storageKey="test:day:filter" items={[{id:'a',title:'Срочная проверка',due_at:yesterday.toISOString(),status:'in_progress',source:'manual'},{id:'b',title:'План на неделю',due_at:later.toISOString(),status:'open',source:'manual'}]}/>);
 fireEvent.click(screen.getByRole('button',{name:'До конца дня · 1'}));expect(screen.queryByText('План на неделю')).toBeNull();expect(screen.getByText('Срочная проверка')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Все · 2'}));expect(screen.getByText('План на неделю')).toBeTruthy();
});
it('offers creation only when permitted and explains empty signals',()=>{
 const view=render(<DayTasks title="Мои задачи" storageKey="test:day:empty" items={[]} canCreate/>);
 expect(screen.getByRole('link',{name:'Создать задачу'}).getAttribute('href')).toBe('/tasks?create=1');
 view.rerender(<DayTasks title="Сигналы" storageKey="test:day:signals" items={[]} signals/>);
 expect(screen.queryByRole('link',{name:'Создать задачу'})).toBeNull();expect(screen.getByText('Сигналов сейчас нет')).toBeTruthy();
});
it('searches personal task cards immediately and restores them after clearing',()=>{
 render(<DayTasks title="Мои задачи" storageKey="test:day:search" items={[{id:'a',title:'Проверить новую упаковку',due_at:'2099-01-01T12:00:00Z',status:'open',source:'manual'},{id:'b',title:'Запросить цену поставщика',due_at:'2099-01-01T12:00:00Z',status:'open',source:'manual'}]}/>);
 fireEvent.change(screen.getByLabelText('Поиск: Мои задачи'),{target:{value:'упаковку'}});expect(screen.getByText('Проверить новую упаковку')).toBeTruthy();expect(screen.queryByText('Запросить цену поставщика')).toBeNull();
 fireEvent.change(screen.getByLabelText('Поиск: Мои задачи'),{target:{value:'нет совпадений'}});expect(screen.getByText('Ничего не найдено')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Очистить поиск'}));expect(screen.getByText('Запросить цену поставщика')).toBeTruthy();
});
it('limits Today to five tasks and keeps its full queue link',()=>{
 const items=Array.from({length:6},(_,index)=>({id:String(index),title:'Личная задача '+index,due_at:'2099-01-01T12:00:00Z',status:'open',source:'manual'}));
 render(<NearestTasks items={items} total={6} pending={false} error={null} retry={()=>{}} canCreate/>);
 expect(screen.getAllByRole('listitem')).toHaveLength(5);
 expect(screen.queryByText('Личная задача 5')).toBeNull();
 expect(screen.getByRole('link',{name:'Все задачи'}).getAttribute('href')).toBe('/tasks?scope=mine');
});
it('does not disguise a failed personal queue as an empty queue',()=>{
 render(<NearestTasks items={[]} pending={false} error={new Error('Не удалось прочитать задачи')} retry={()=>{}} canCreate/>);
 expect(screen.getByText('Не удалось прочитать задачи')).toBeTruthy();
 expect(screen.queryByText('У вас нет назначенных открытых задач.')).toBeNull();
});
