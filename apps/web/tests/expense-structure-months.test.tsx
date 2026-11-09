import {render,screen,within} from '@testing-library/react';
import {expect,it} from 'vitest';
import {ExpenseStructureMonths} from '../features/finance/ExpenseStructureMonths';
import type {ExpenseStructureReport,StructureRow} from '../features/finance/expenseStructure';

it('explains incomplete months once above the matrix and keeps unknown amounts unknown',()=>{
 const row:StructureRow={key:'commission',group:'marketplace',label:'Комиссия площадки',amount:null,share:null,per_unit:null,previous_share:null,source:'WB',complete:false};
 const total={revenue:'100',units:1,profit_net:null,profit_net_known:null,profit_net_share:null,profit_net_known_share:null,cost_coverage:null,ads_source:''};
 const month={since:'2026-10-01',until:'2026-10-31',rows:[row,{...row,key:'logistics',label:'Логистика'}],total,partial:true,quality:[{key:'access:wb',title:'Нет отчёта WB'},{key:'access:wb',title:'Нет отчёта WB'}]};
 const data:ExpenseStructureReport={...month,months:[month],group_totals:[],groups:[],previous:{since:'2026-09-01',until:'2026-09-30',total},payroll_access:true};
 render(<ExpenseStructureMonths data={data}/>);
 const quality=within(screen.getByRole('complementary',{name:'Полнота данных по месяцам'}));
 expect(quality.getAllByRole('link',{name:'Нет отчёта WB'})).toHaveLength(1);
 expect(quality.getByRole('link',{name:'Нет отчёта WB'}).getAttribute('href')).toBe('/finance/wb');
 const table=within(screen.getByRole('table'));
 expect(table.queryByRole('link',{name:'Нет отчёта WB'})).toBeNull();
 expect(table.getAllByText('нет данных')).toHaveLength(2);
 expect(table.getAllByText('—')).toHaveLength(2);
});
