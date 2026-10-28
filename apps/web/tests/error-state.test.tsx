import {render,screen} from '@testing-library/react';
import {expect,it} from 'vitest';
import {ErrorState} from '../ui';

const failure=(status:number,message:string)=>Object.assign(new Error(message),{status});
it('offers no retry for a missing record, but keeps it when access may be granted',()=>{
 const {rerender}=render(<ErrorState error={failure(503,'Сервис недоступен')} retry={()=>{}}/>);
 expect(screen.getByRole('button',{name:'Повторить'})).toBeTruthy();
 rerender(<ErrorState error={failure(404,'Задача не найдена')} retry={()=>{}}/>);
 expect(screen.getByRole('heading',{name:'Не найдено'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Повторить'})).toBeNull();
 rerender(<ErrorState error={failure(403,'Нет доступа')} retry={()=>{}}/>);
 expect(screen.getByRole('heading',{name:'Недостаточно прав доступа'})).toBeTruthy();expect(screen.getByRole('button',{name:'Повторить'})).toBeTruthy();
});
