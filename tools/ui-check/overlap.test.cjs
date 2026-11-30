const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PW);
const {cardOverlap}=require('./card-overlap.cjs');

test('detects overflow from a fixed-height card and ignores folded content',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844}});
  await page.setContent('<article data-ui="record-card" style="height:20px"><div style="height:80px">Synthetic</div></article>');
  assert.ok((await page.evaluate(cardOverlap)).issues.length);
  await page.setContent('<article data-ui="record-card"><details><summary>More</summary><div style="height:800px">Folded synthetic content</div></details></article>');
  assert.deepEqual((await page.evaluate(cardOverlap)).issues,[]);
 }finally{await browser.close()}
});
