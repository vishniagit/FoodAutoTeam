const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require(process.env.PW);
const {cardOverlap}=require('./card-overlap.cjs');

test('detects the pre-480ca37 fixed-height regression with actual workspace styles',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844}});
  const workspace=fs.readFileSync('apps/web/ui/workspace.css','utf8');
  const density=fs.readFileSync('apps/web/ui/density.css','utf8');
  const html='<div class="fat fat-shell" data-ui="app-shell" data-density="comfortable"><div class="fat-content"><table class="fat-table fat-sales"><tbody><tr><td>Синтетический товар с длинным названием для проверки переноса текста</td><td data-label="Выручка">123 456 ₽</td><td data-label="Продано">150 шт.</td><td data-label="К прошлому">+10 %</td></tr></tbody></table><article data-ui="record-card"><p>Синтетическая карточка</p></article></div></div>';
  await page.setContent('<style>'+workspace+density+'</style>'+html);
  const current=await page.evaluate(cardOverlap);
  assert.equal(current.checked,2);
  assert.deepEqual(current.issues,[]);
  // This is the sole row-growth rule added in 480ca37. Removing it reproduces
  // the old cascade (density.css forces a 48px grid row).
  const before=workspace.replace(/\.fat-shell\[data-ui=app-shell\] \.fat-table:is\(\.fat-sales,\.fat-unit,\.fat-pnl\) tbody tr\{height:auto;\}/,'');
  assert.notEqual(before,workspace,'the regression fixture must remove the real fix');
  await page.setContent('<style>'+before+density+'</style>'+html);
  assert.ok((await page.evaluate(cardOverlap)).issues.some(issue=>issue.reason==='content below card'));
  await page.setContent('<article data-ui="record-card" style="height:20px"><div style="height:80px">Synthetic</div></article>');
  assert.ok((await page.evaluate(cardOverlap)).issues.length);
  await page.setContent('<article data-ui="record-card"><details><summary>More</summary><div style="height:800px">Folded synthetic content</div></details></article>');
  assert.deepEqual((await page.evaluate(cardOverlap)).issues,[]);
 }finally{await browser.close()}
});
