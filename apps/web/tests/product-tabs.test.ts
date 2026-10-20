import {expect,it} from 'vitest';
import {PRODUCT_TABS,productTabTarget} from '../lib/productTabs';
import {productHref} from '../lib/productContext';
it('maps all four previous tabs into six workspaces without dropping context',()=>{
 expect(PRODUCT_TABS).toHaveLength(6);
 for(const[old,tab]of[['channels','data'],['history','data'],['economics','sales'],['supply','stock']]){
  const target=productTabTarget(old);expect(target).toEqual({tab,section:old});
  const href=new URL(productHref('a/b',new URLSearchParams('q=чай&offset=25&view=tiles&from=2026-10-01&to=2026-10-07&sku=wrong'),old),'http://test');
  expect(href.pathname).toBe('/products/a%2Fb/'+tab);expect(href.hash).toBe('#'+old);expect(href.searchParams.get('q')).toBe('чай');expect(href.searchParams.get('offset')).toBe('25');expect(href.searchParams.get('from')).toBe('2026-10-01');expect(href.searchParams.has('sku')).toBe(false);
 }
});
