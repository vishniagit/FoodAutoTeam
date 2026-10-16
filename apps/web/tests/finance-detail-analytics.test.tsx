import {describe,expect,it,vi} from 'vitest';
import {render,screen} from '@testing-library/react';
import {unitSummary} from '../features/finance/UnitAnalytics';
import {ExpenseAnalytics,mappedArticles} from '../features/finance/ExpenseAnalytics';

vi.mock('../features/finance/FinancialChart',()=>({FinancialChart:({title}:{title:string})=><section aria-label={title}/> }));
const unit=(profit:string|null,margin:number|null,provider='wb')=>({id:'sku',name:'Гранола',provider,profit,margin,includes_logistics:false});

describe('detailed financial analytics',()=>{
 it('counts offers per marketplace and keeps zero profit known',()=>{
  const data=unitSummary([unit('30',30),unit('-10',-10,'ozon'),unit('0',0),unit(null,null)]);
  expect(data).toMatchObject({profitable:1,losses:1,lowMargin:2,unknown:1});
  expect(data.known).toHaveLength(3);
  expect(data.ranking.map(p=>p.amount)).toEqual([-10,0,30]);
 });
 it('does not invent a profit for an unknown value even if margin is provided',()=>{
  expect(unitSummary([unit(null,15)]).ranking).toEqual([]);
 });
 it('groups source amounts once without counting allocated shares twice',()=>{
  expect(mappedArticles([{article_code:'commission',amount:'-100'},{article_code:'commission',amount:'20'},{article_code:'ads',amount:'-30'},{article_code:'revenue',amount:'200'}])).toEqual([{name:'Выручка',amount:200},{name:'Комиссия',amount:-80},{name:'Реклама',amount:-30}]);
 });
 it('leaves unavailable expense totals unknown and hides the chart',()=>{
  render(<ExpenseAnalytics result={{totals:null,items:[],unmatched:[]}}/>);
  expect(screen.queryByLabelText('Сводка разнесения выбранных источников')).toBeNull();
  expect(screen.queryByLabelText('Разнесённые суммы по статьям')).toBeNull();
 });
});
