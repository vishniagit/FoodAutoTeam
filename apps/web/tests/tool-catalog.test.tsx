import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {ToolCatalog} from '../features/workspace/ToolCatalog';
import {serviceTools} from '../lib/retainedTools';
import {routes} from '../lib/nav';
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head','admin'],permissions:[...routes.flatMap(route=>route.permission?[route.permission]:[]),...serviceTools.flatMap(tool=>tool.permission?[tool.permission]:[])]})}));
it('offers searchable, real destinations for all tools outside the sidebar',()=>{
 render(<ToolCatalog/>);expect(screen.getByRole('heading',{level:1}).textContent).toBe('Служебные инструменты');expect(screen.getAllByRole('link')).toHaveLength(serviceTools.length+1);
 fireEvent.change(screen.getByRole('searchbox',{name:'Поиск служебных инструментов'}),{target:{value:'Проверка каталога'}});expect(screen.getAllByRole('link')).toHaveLength(1);expect(screen.getByRole('link').getAttribute('href')).toBe('/tools/quality');
 fireEvent.change(screen.getByRole('searchbox',{name:'Поиск служебных инструментов'}),{target:{value:'несуществующийинструмент'}});expect(screen.getByRole('status').textContent).toContain('не найдены');
});
