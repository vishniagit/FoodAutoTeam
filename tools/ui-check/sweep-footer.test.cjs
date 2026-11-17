const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PW);
const {detect}=require('./sweep.cjs');

test('visible document bounds respect opaque fixed footers without masking real overlaps',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox']});
  try {
    const page=await browser.newPage({viewport:{width:390,height:844}});
    const fixture=(background='white',position='fixed',extra='')=>`<style>
      body{margin:0;min-height:1600px;font:16px/24px sans-serif}
      main p{position:absolute;top:800px;left:20px;margin:0}
      nav{position:${position};bottom:0;left:0;width:100%;height:64px;z-index:70;background:${background}}
      nav span{position:absolute;top:20px;left:20px}
      </style><main><p>Данные страницы</p></main><nav><span>Навигация</span>${extra}</nav>`;
    const overlaps=async()=> (await page.evaluate(detect)).filter(d=>d.type==='text-overlap');
    await page.setContent(fixture());
    assert.deepEqual(await overlaps(),[], 'document under an opaque scrollport edge is occluded');
    await page.setContent(fixture('transparent'));
    assert.ok((await overlaps()).length, 'transparent footer does not hide document text');
    await page.setContent(fixture('rgba(255,255,255,0.5)'));
    assert.ok((await overlaps()).length, 'translucent footer does not hide document text');
    await page.setContent(fixture('white','absolute'));
    // Absolute footer is at the viewport bottom because body is not positioned.
    assert.ok((await overlaps()).length, 'non-fixed overlaps still fail');
    await page.setContent(fixture('white','fixed','<span>Второй пункт</span>'));
    assert.ok((await overlaps()).some(d=>d.text.includes('Второй пункт')), 'overlap inside the footer still fails');
    await page.setContent(fixture()+'<div style="position:fixed;z-index:90;bottom:20px;left:20px"><span>Панель выше навигации</span></div>');
    assert.ok((await overlaps()).length, 'content painted above the footer is still checked');
  } finally {await browser.close();}
});
