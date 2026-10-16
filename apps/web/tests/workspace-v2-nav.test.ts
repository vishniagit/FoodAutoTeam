import {describe,it,expect} from 'vitest';
import {sections,routeFor,allowed} from '../lib/nav';
import {money,timestamp} from '../lib/format';
describe('workspace v2 contracts',()=>{
 it('chooses a child route permission before its parent',()=>{expect(sections).toHaveLength(7);expect(routeFor('/supply/stock')?.permission).toBe('catalog.read');expect(allowed(routeFor('/finance/unit')!,['catalog.read'])).toBe(false);});
 it('makes packaging design a direct section with the designer permission',()=>{const section=sections.find(item=>item.href==='/products/design');expect(section?.label).toBe('Новые продукты');expect(allowed(section!,['design.read'])).toBe(true);expect(allowed(section!,['catalog.read'])).toBe(false);expect(routeFor('/products/design')?.permission).toBe('design.read');});
 it('represents missing money and UTC dates consistently',()=>{expect(money(null)).toBe('—');expect(timestamp('2026-10-11T06:00:00')).toContain('09:00');});
});
