import {describe,expect,it} from 'vitest';
import {find,sectionKey,slug} from '../features/team/Knowledge';
const doc=(title:string,sections:[string,string][])=>({id:title,code:'',version:1,revision:1,version_id:'',title,owner:'Руководитель',source_ref:'',effective_from:'',review_on:'',review:'ok' as const,
 archived:false,upcoming:false,access_roles:[],readable:true,sections:sections.map(([t,x],i)=>({key:'s'+(i+1),title:t,text:x})),updated_at:'',history:[]});
describe('knowledge base',()=>{
 it('makes a valid document code from a Russian title',()=>{
  expect(slug('Приёмка партии на складе','ab12')).toBe('priemka-partii-na-sklade-ab12');
  expect(slug('2026: этикетки','x1y2')).toBe('doc-2026-etiketki-x1y2');
  expect(slug('???','q9w8')).toBe('doc-q9w8');
  expect(slug('Щёки','zz00')).toMatch(/^[a-z][a-z0-9_-]{2,79}$/);
 });
 it('picks a section key not used yet',()=>{
  expect(sectionKey([{key:'s1'},{key:'s2'}])).toBe('s3');
  expect(sectionKey([{key:'s1'},{key:'s3'}])).toBe('s4');
  expect(sectionKey([{key:'s3'},{key:'s4'}])).toBe('s5');
 });
 it('finds documents by every word and names the section that matched',()=>{
  const items=[doc('Приёмка партии',[['Документы','Сверить декларацию и срок годности']]),doc('Ответы на отзывы',[['Тон','Вежливо, без шаблонов']])];
  expect(find(items,'').length).toBe(2);
  expect(find(items,'срок ГОДНОСТИ').map(f=>[f.doc.title,f.hit])).toEqual([['Приёмка партии','Документы']]);
  expect(find(items,'приемка').map(f=>f.hit)).toEqual(['']);
  expect(find(items,'отзывы декларация')).toEqual([]);
 });
});
