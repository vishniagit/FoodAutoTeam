import {describe,expect,it} from 'vitest';
import {risk} from '../features/supply/Orders';

describe('delivery delay risk',()=>{
 it('names the day stock runs out and the shortfall',()=>{
  const r=risk({state:'shortage_risk',reasons:[],additional_unmet_units:'40',baseline:{first_shortage_on:null,shortage_days:0,total_unmet_units:'0'},delayed:{first_shortage_on:'2030-03-10',shortage_days:8,total_unmet_units:'39.2'}});
  expect(r.tone).toBe('bad');expect(r.text).toContain('Товар закончится 10 марта 2030');expect(r.text).toContain('не хватит около 40 шт.');expect(r.text).toContain('Без переноса нехватки не было бы.');
 });
 it('says when stock is enough',()=>{
  expect(risk({state:'no_shortage_in_horizon',reasons:[],baseline:null,delayed:null,additional_unmet_units:null}).tone).toBe('ok');
 });
 it('explains missing data in words',()=>{
  const r=risk({state:'insufficient_data',reasons:['no_saved_daily_forecast','forecast_unknown_demand','stock_unknown'],baseline:null,delayed:null,additional_unmet_units:null});
  expect(r.text).toBe('Оценить нехватку не получилось: нет свежего прогноза продаж, неизвестен остаток на складе.');
 });
});
