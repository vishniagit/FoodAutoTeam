import {fireEvent,render,screen,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {PageHeader,KpiRow,Section,Button} from '../ui';
import {PeriodPicker} from '../ui/PeriodPicker';
import {PageOptions} from '../ui/PageTools';
import {WorkspaceNavigationProvider} from '../ui/WorkspaceNavigationContext';
const nav=vi.hoisted(()=>({push:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/products',useSearchParams:()=>new URLSearchParams('q=чай&sku=sku-a&period=30'),useRouter:()=>nav}));
it('keeps one primary action and selects periods from a keyboard-accessible menu',()=>{
 const {container}=render(<PageHeader title="Товары" period={<PeriodPicker/>} primary={<Button>Создать товар</Button>}/>);
 const header=container.querySelector('[data-ui=page-header]')!;expect(header.querySelectorAll('select')).toHaveLength(0);expect(header.querySelectorAll('.fat-button-primary')).toHaveLength(1);
 fireEvent.click(screen.getByRole('button',{name:'Период: 30 дней'}));fireEvent.click(screen.getByRole('menuitem',{name:'7 дней'}));
 const [href,options]=nav.push.mock.calls.at(-1)!;const params=new URL(href,'https://test').searchParams;expect(params.get('q')).toBe('чай');expect(params.get('sku')).toBe('sku-a');expect(params.get('period')).toBe('7');expect(params.get('from')).toMatch(/^\d{4}-\d{2}-\d{2}$/);expect(options).toEqual({scroll:false});
});
it('combines page actions, help and density in one menu',()=>{
 render(<WorkspaceNavigationProvider pageMenu={extras=><PageOptions path="/products" compact onCompact={vi.fn()}>{extras}</PageOptions>}><PageHeader title="Товары" menu={<button>Экспорт</button>}/></WorkspaceNavigationProvider>);
 fireEvent.click(screen.getByLabelText('Меню страницы'));expect(screen.getByRole('button',{name:'Экспорт',hidden:true})).toBeTruthy();expect(screen.getByText('Как работать')).toBeTruthy();expect(screen.getByRole('group',{name:'Плотность интерфейса',hidden:true})).toBeTruthy();expect(screen.getAllByLabelText('Меню страницы')).toHaveLength(1);
});
it('limits the initial KPI row and reveals all metrics on request',()=>{
 const items=Array.from({length:5},(_,index)=>({label:'Показатель '+index,value:index,delta:index===0?'+5%':undefined,trend:index===0?[2,5,3]:undefined}));
 render(<KpiRow items={items}/>);const row=within(screen.getByRole('region',{name:'Ключевые показатели'}));expect(row.getAllByRole('article')).toHaveLength(4);expect(row.getByRole('img',{name:'Динамика: Показатель 0'})).toBeTruthy();expect(row.getByText('+5%')).toBeTruthy();
 fireEvent.click(row.getByRole('button',{name:'Все показатели · 5'}));expect(row.getAllByRole('article')).toHaveLength(5);fireEvent.click(row.getByRole('button',{name:'Свернуть показатели'}));expect(row.getAllByRole('article')).toHaveLength(4);
});
it('hides explicitly empty panels while preserving a meaningful zero',()=>{
 render(<><Section title="Пустая" hideWhenEmpty empty><p>Нет записей</p></Section><Section title="Нулевая" hideWhenEmpty><span>0</span></Section></>);expect(screen.queryByText('Пустая')).toBeNull();expect(screen.getByText('0')).toBeTruthy();
});
