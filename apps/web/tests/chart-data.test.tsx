import {render,screen} from '@testing-library/react';
import {expect,it} from 'vitest';
import {ChartData} from '../ui/ChartData';

it('lists the numbers behind a chart and stays out of the way without them',()=>{
 const {container,rerender}=render(<ChartData rows={[{key:'wb',label:'Wildberries',value:'1 200 ₽',note:'К выплате: 900 ₽'}]}/>);
 expect(screen.getByText('Данные графика')).toBeTruthy();
 expect(screen.getByText('Wildberries')).toBeTruthy();
 expect(screen.getByText('К выплате: 900 ₽')).toBeTruthy();
 rerender(<ChartData rows={[]}/>);
 expect(container.querySelector('details')).toBeNull();
});
