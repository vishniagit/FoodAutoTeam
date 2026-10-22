const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PW);
const {pageOverflow}=require('./page-overflow.cjs');

test('ignores accessible one-pixel labels and folded content, but detects visible clipping',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844}});
  await page.setContent('<div style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)"><span style="display:block;width:200px">Synthetic accessible label</span></div><details><summary>More</summary><div style="width:1px;overflow:hidden"><span style="display:block;width:200px">Synthetic folded content</span></div></details>');
  assert.deepEqual((await page.evaluate(pageOverflow)).out,[]);
  await page.setContent('<div style="width:120px;overflow:hidden"><span style="display:block;width:200px">Synthetic visible clipping</span></div>');
  assert.ok((await page.evaluate(pageOverflow)).out.length);
  await page.setContent('<div style="width:120px;overflow:auto"><span style="display:block;width:200px">Synthetic scrollable table</span></div>');
  assert.deepEqual((await page.evaluate(pageOverflow)).out,[]);
  await page.setContent('<div class="fat-table-wrap" style="width:120px;overflow:auto"><table class="fat-sales" style="width:600px"><tbody><tr><td>Synthetic desktop data</td></tr></tbody></table></div>');
  assert.deepEqual((await page.evaluate(pageOverflow)).out,[]);
  await page.addStyleTag({content:'.fat-sales tbody tr{display:grid}'});
  assert.ok((await page.evaluate(pageOverflow)).out.some(issue=>issue.startsWith('card table')));
 }finally{await browser.close()}
});
