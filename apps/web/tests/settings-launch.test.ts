import {describe,expect,it} from 'vitest';
import {facts} from '../features/settings/Launch';

describe('system launch',()=>{
 it('says what each setting check found',()=>{
  expect(facts({key:'role_coverage',counts:{covered_roles:6,required_roles:8,missing_roles:['buyer','logistician']}})).toBe('Назначено ролей: 6 из 8 · нет: Закупщик, Логист');
  expect(facts({key:'catalog',counts:{active_skus:90,incomplete_skus:12}})).toBe('Активных товаров: 90 · без названия, категории, бренда или штрихкода: 12');
  expect(facts({key:'calendar',counts:{saved_version:0}})).toContain('не сохранён');
  expect(facts({key:'approvals',counts:{enabled_policies:2,unstaffed_roles:[]}})).toBe('Включено правил согласования: 2');
 });
});
