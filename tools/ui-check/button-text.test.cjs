const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PW);
const {buttonTextOverflow}=require('./button-text.cjs');
test('detects squeezed tabs and filters without a page overflow',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844}});
  await page.setContent('<button style="width:44px;white-space:nowrap">Все площадки</button>');
  assert.equal((await page.evaluate(buttonTextOverflow)).length,1);
  await page.setContent('<button style="width:max-content;flex-shrink:0">Все площадки</button><button hidden style="width:4px">Hidden label</button>');
  assert.deepEqual(await page.evaluate(buttonTextOverflow),[]);
  await page.setContent('<button style="width:90px;position:relative"><span class="sr-only" style="position:absolute;width:1px;height:1px;overflow:hidden">Long accessible description for screen readers</span>В работе</button>');
  assert.deepEqual(await page.evaluate(buttonTextOverflow),[]);
 }finally{await browser.close()}
});
