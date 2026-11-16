const {test}=require('node:test');
const assert=require('node:assert/strict');
const {shadowView}=require('./view-shadow.cjs');
test('view preferences retain their identity and version in local-only responses',()=>{
  const draft={name:'Сетка',kind:'grid',column_widths:{price:180},version:4};
  assert.deepEqual(shadowView('PATCH','/api/v3/tables/system%3Aproducts/views/view-1',draft),{...draft,table_id:'system:products',id:'view-1',version:5});
  assert.equal(shadowView('POST','/api/v3/tables/table-1/views',{name:'Канбан',kind:'kanban'}).kind,'kanban');
  for(const path of ['/api/v3/tables/table-1/rows','/api/v3/tables/table-1/columns','/api/v3/tables/table-1','/api/v3/expenses'])assert.equal(shadowView('PATCH',path,draft),undefined);
  assert.equal(shadowView('GET','/api/v3/tables/table-1/views/view-1',draft),undefined);
});
