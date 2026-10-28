const test=require('node:test'),assert=require('node:assert');
const {tabRows}=require('./tab-rows.cjs');
// A tiny stand-in for the DOM: one row whose current tab sits past its right edge.
function fake({tabLeft,overflow=true,arrows=1}){
 const current={textContent:'Бюджет',getBoundingClientRect:()=>({left:tabLeft,right:tabLeft+100})};
 const nav={clientWidth:300,scrollWidth:overflow?600:300,getAttribute:()=>'Вкладки',getBoundingClientRect:()=>({left:0,right:300}),querySelector:()=>current,parentElement:{querySelectorAll:()=>({length:arrows})}};
 global.document={querySelectorAll:()=>[nav]};
}
test('flags a current tab outside its row',()=>{fake({tabLeft:450});assert.match(tabRows()[0].problem,/out of view/);});
test('accepts a visible current tab',()=>{fake({tabLeft:120});assert.equal(tabRows()[0].problem,'');});
test('flags a scrolling row without arrows',()=>{fake({tabLeft:120,arrows:0});assert.equal(tabRows()[0].problem,'scrolls without arrows');});
