import {beforeEach, describe, expect, it, vi} from 'vitest';
import {fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import {MarketplaceSalesReport} from '../components/MarketplaceSalesReport';
import {api} from '../lib/api';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockApi=vi.mocked(api);
const user={roles:['head'],permissions:['marketplace_reports.read','marketplace_reports.sync'],role_names:{},demo:true};
const totals={sales_quantity:3,returns_quantity:1,sales_amount:'300.00',returns_amount:'100.00',net_quantity:2,net_amount:'200.00'};
const product=(sku:string,article:string,quantity:number,amount:string)=>({...totals,sku,article,name:'',sales_quantity:quantity,sales_amount:amount,net_amount:amount});
beforeEach(()=>{
  mockApi.mockReset();
  mockApi.mockImplementation(async(path)=>{
    const params=new URLSearchParams(path.split('?')[1]);
    const since=params.get('since')!,until=params.get('until')!;
    return {since,until,sources:['wb','ozon'].map(provider=>({
      provider,configured:true,next_retry_at:provider==='wb'?'2099-01-01T00:00:00Z':null,
      report:{provider,since,until,updated_at:'2026-10-10T12:00:00Z',notes:'Проверенные операции',operation_count:4,totals,
        daily:[{...totals,day:until}],products:[product('sku-a','Первый товар',1,'100.00'),product('sku-b','Второй товар',2,'200.00')]}
    }))};
  });
});

describe('Листы продаж маркетплейсов',()=>{
  it('показывает время автоматического продолжения при длительной паузе',async()=>{
    mockApi.mockImplementation(async(path)=>{
      if(path==='/marketplace-reports/sync')return {id:'paused',since:'2026-10-10',until:'2026-10-10',status:'queued',waiting:true,next_attempt_at:'2099-01-01T13:05:00Z',pages:1,progress:'Повторите через 116 мин.',results:{}};
      return {since:'2026-10-10',until:'2026-10-10',sources:[{provider:'wb',configured:true,report:null,next_retry_at:null}]};
    });
    render(<MarketplaceSalesReport user={user} initialPeriod={{since:'2026-10-10',until:'2026-10-10'}}/>);
    await waitFor(()=>expect(screen.getByRole('button',{name:'Обновить Wildberries'}).hasAttribute('disabled')).toBe(false));
    fireEvent.click(screen.getByRole('button',{name:'Обновить Wildberries'}));
    await screen.findByText('Ожидаем следующего запроса');
    expect(screen.getByText(/Продолжим автоматически после 16:05 мск/)).toBeTruthy();
    expect(screen.queryByText(/Это может занять несколько минут/)).toBeNull();
  });
  it('разделяет площадки и учитывает ограничение обновлений',async()=>{
    render(<MarketplaceSalesReport user={user}/>);
    await screen.findByRole('button',{name:'Обновить Wildberries'});
    await waitFor(()=>expect(screen.getByRole('button',{name:'Обновить Wildberries'}).hasAttribute('disabled')).toBe(true));
    expect(screen.queryByRole('heading',{name:'Ozon'})).toBeNull();
    fireEvent.keyDown(screen.getByRole('tab',{name:/Wildberries/}),{key:'ArrowRight'});
    expect(screen.getByRole('heading',{name:'Ozon'})).toBeTruthy();
    expect(screen.getByRole('button',{name:'Обновить Ozon'}).hasAttribute('disabled')).toBe(false);
  });
  it('выбирает семь дней из сохранённых отчётов и показывает дни без операций нулями',async()=>{
    render(<MarketplaceSalesReport user={user}/>);
    await screen.findByRole('group',{name:'График продаж и возвратов Wildberries'});
    fireEvent.click(screen.getByRole('button',{name:'7 дней'}));
    await waitFor(()=>expect(mockApi).toHaveBeenCalledTimes(2));
    const chart=await screen.findByRole('group',{name:'График продаж и возвратов Wildberries'});
    expect(within(chart).getAllByRole('button')).toHaveLength(7);
    fireEvent.click(screen.getByRole('button',{name:'Количество на графике'}));
    expect(within(chart).getAllByRole('button')[0].getAttribute('aria-label')).toContain('продажи 0 шт.');
    expect(within(chart).getAllByRole('button')[6].getAttribute('aria-label')).toContain('продажи 3 шт.');
    expect(mockApi.mock.calls.every(call=>call[1]!=='POST')).toBe(true);
  });
  it('фильтрует товары и не применяет некорректный период',async()=>{
    render(<MarketplaceSalesReport user={user}/>);
    const table=await screen.findByRole('table');
    await waitFor(()=>expect(within(table).getAllByRole('row')).toHaveLength(3));
    fireEvent.change(screen.getByRole('searchbox',{name:'Поиск товара в отчёте'}),{target:{value:'sku-a'}});
    expect(within(table).getAllByRole('row')).toHaveLength(2);
    expect(within(table).queryByText('Второй товар')).toBeNull();
    fireEvent.change(screen.getByLabelText('Начало периода продаж'),{target:{value:'2020-01-01'}});
    expect(screen.getByRole('button',{name:'Показать отчёт'}).hasAttribute('disabled')).toBe(true);
    expect(mockApi).toHaveBeenCalledTimes(1);
  });
  it('открывает последний сохранённый период, если за новый день отчётов ещё нет',async()=>{
    const previous={since:'2026-10-09',until:'2026-10-09',sources:[]};
    mockApi.mockResolvedValueOnce({since:'2026-10-10',until:'2026-10-10',sources:[{provider:'wb',report:null},{provider:'ozon',report:null}]}).mockResolvedValueOnce(previous);
    render(<MarketplaceSalesReport user={user}/>);
    await waitFor(()=>expect(screen.getByLabelText('Начало периода продаж')).toHaveProperty('value','2026-10-09'));
    expect(mockApi.mock.calls.some(([path])=>path==='/marketplace-reports/latest')).toBe(true);
    expect(mockApi.mock.calls.every(([,method])=>method!=='POST')).toBe(true);
  });
  it('не заменяет явно выбранный пустой период предыдущим отчётом',async()=>{
    render(<MarketplaceSalesReport user={user}/>);
    await screen.findByRole('table');
    mockApi.mockResolvedValueOnce({since:'2026-10-10',until:'2026-10-10',sources:[{provider:'wb',configured:true,report:null,next_retry_at:null},{provider:'ozon',configured:true,report:null,next_retry_at:null}]});
    fireEvent.click(screen.getByRole('button',{name:'Сегодня'}));
    await screen.findByText('За этот период пока нет отчёта');
    expect(mockApi.mock.calls.some(([path])=>path==='/marketplace-reports/latest')).toBe(false);
  });

});
