import {act,render,screen} from '@testing-library/react';
import {useEffect,useState} from 'react';
import {expect,it,vi} from 'vitest';
import {PageFiltersContext,PageHeader,useFilterSlot} from '../ui/PageHeader';
vi.mock('../ui/WorkspaceNavigationContext',()=>({usePageActions:()=>null,usePageTabs:()=>null,usePageMenu:()=>null,usePageHelp:()=>undefined}));

function Wrapper({children}:{children:React.ReactNode}){
 const slot=useFilterSlot(),filters=<div role="group" aria-label="Отбор">фильтр</div>;
 return <PageFiltersContext.Provider value={{slot,filters}}>{slot.orphan()&&filters}{children}</PageFiltersContext.Provider>;
}
function Late(){const [ready,setReady]=useState(false);useEffect(()=>{const t=setTimeout(()=>setReady(true),10);return()=>clearTimeout(t)},[]);return ready?<PageHeader title="Отчёт"/>:<p>Загрузка…</p>;}

it('shows the filters once: in the first header, above content without one, and back in a header that loads later',()=>{
 vi.useFakeTimers();
 const {unmount}=render(<Wrapper><PageHeader title="Продажи"/><PageHeader title="Вложенный"/></Wrapper>);
 expect(screen.getAllByRole('group',{name:'Отбор'})).toHaveLength(1);
 expect(screen.getByRole('group',{name:'Отбор'}).closest('header')).toBeTruthy();
 unmount();
 render(<Wrapper><Late/></Wrapper>);
 expect(screen.getAllByRole('group',{name:'Отбор'})).toHaveLength(1);
 expect(screen.getByRole('group',{name:'Отбор'}).closest('header')).toBeNull();
 act(()=>{vi.advanceTimersByTime(20)});
 expect(screen.getAllByRole('group',{name:'Отбор'})).toHaveLength(1);
 expect(screen.getByRole('group',{name:'Отбор'}).closest('header')).toBeTruthy();
 vi.useRealTimers();
});

it('keeps one filter group when loaded content remounts its header',()=>{
 function Report({loaded}:{loaded:boolean}){return loaded?<section><PageHeader title="Отчёт"/><p>Данные загружены</p></section>:<PageHeader title="Загрузка отчёта"/>}
 const {rerender}=render(<Wrapper><Report loaded={false}/></Wrapper>);
 expect(screen.getAllByRole('group',{name:'Отбор'})).toHaveLength(1);
 rerender(<Wrapper><Report loaded/></Wrapper>);
 expect(screen.getAllByRole('group',{name:'Отбор'})).toHaveLength(1);
 expect(screen.getByRole('group',{name:'Отбор'}).closest('header')).toBeTruthy();
});
