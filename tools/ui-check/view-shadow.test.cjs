const {test}=require('node:test');
const assert=require('node:assert/strict');
const {shadowView, explainUsingShadowView}=require('./view-shadow.cjs');
test('view preferences retain their identity and version in local-only responses',()=>{
  const draft={name:'Сетка',kind:'grid',column_widths:{price:180},version:4};
  assert.deepEqual(shadowView('PATCH','/api/v3/tables/system%3Aproducts/views/view-1',draft),{...draft,table_id:'system:products',id:'view-1',version:5});
  assert.equal(shadowView('POST','/api/v3/tables/table-1/views',{name:'Канбан',kind:'kanban'}).kind,'kanban');
  for(const path of ['/api/v3/tables/table-1/rows','/api/v3/tables/table-1/columns','/api/v3/tables/table-1','/api/v3/expenses'])assert.equal(shadowView('PATCH',path,draft),undefined);
  assert.equal(shadowView('GET','/api/v3/tables/table-1/views/view-1',draft),undefined);
});

test('aggregate explanation keeps real filters and omits the view made inside the browser',()=>{
  const view = shadowView('POST','/api/v3/tables/system%3Aproducts/views',{name:'Канбан',kind:'kanban'});
  const filters = {table_id:view.table_id, group_by:['status'], filters:[], operation:'count'};
  const body = {source:'ai_table', metric:'aggregate', filters:{...filters, view_id:view.id}};
  assert.deepEqual(explainUsingShadowView(body), {...body, filters});
  assert.equal(explainUsingShadowView({...body, filters:{...filters, view_id:'saved-view'}}), undefined);
  assert.equal(explainUsingShadowView({...body, source:'sales'}), undefined);
});
