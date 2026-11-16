const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PW);
const {layoutRhythm,compareHeading}=require('./layout-rhythm.cjs');
test('layout-rhythm catches unequal controls, crowded fields/text, and shifted headings',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page=await browser.newPage();
    await page.setContent(`<style>*{box-sizing:border-box}body{margin:24px;font:14px/1.5 sans-serif}.card{border:1px solid;padding:0}h2,p{margin:0}.toolbar{display:flex}button{height:36px}input{height:40px}</style><main><h1>Товары</h1><div class="toolbar"><button>Фильтр</button><input aria-label="Поиск"></div><section class="card"><h2>Форма</h2><div class="field"><label>Название<input></label></div><p>Подсказка</p></section></main>`);
    const broken=await page.evaluate(layoutRhythm);
    assert(broken.defects.some(d=>d.detail.startsWith('toolbar heights')));
    assert(broken.defects.some(d=>d.detail.startsWith('card inset')));
    await page.addStyleTag({content:'.card{padding:24px}.toolbar input{height:36px}'});
    const fixed=await page.evaluate(layoutRhythm);
    assert.deepEqual(fixed.defects,[]);
    await page.locator('.card').evaluate(el=>el.insertAdjacentHTML('beforeend','<span class="number-ink" aria-hidden="true" style="display:block;margin-left:-24px">1 234 567 ₽</span>'));
    assert((await page.evaluate(layoutRhythm)).defects.some(d=>d.text==='1 234 567 ₽'));
    await page.locator('.number-ink').evaluate(el=>el.remove());
    await page.locator('.card').evaluate(el=>el.insertAdjacentHTML('beforeend','<div class="wide" style="overflow:auto;width:160px"><strong style="display:block;width:2000px">'+('Широкая подпись '.repeat(150))+'</strong></div>'));
    assert.deepEqual((await page.evaluate(layoutRhythm)).defects,[]);
    await page.locator('.wide').evaluate(el=>el.style.overflow='hidden');
    assert((await page.evaluate(layoutRhythm)).defects.length>0);
    await page.locator('.wide').evaluate(el=>el.remove());
    assert.equal(compareHeading({...fixed.heading,top:fixed.heading.top+3},fixed.heading).length,1);
    assert.deepEqual(compareHeading({...fixed.heading,top:fixed.heading.top+2},fixed.heading),[]);
    await page.locator('main').evaluate(el=>el.insertAdjacentHTML('beforeend','<section class="card" hidden><p>Hidden</p></section>'));
    assert.deepEqual((await page.evaluate(layoutRhythm)).defects,[]);
  }finally{await browser.close()}
});
