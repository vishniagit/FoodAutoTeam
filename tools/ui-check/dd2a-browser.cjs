/** Exercise the DD2a read-only flows in the visual sweep. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const work = path.resolve(process.argv[2]);
assert.equal(path.dirname(work), '/tmp');
assert.ok(path.basename(work).startsWith('codex-DD2a-'));
const fixture = JSON.parse(fs.readFileSync(path.join(work, 'routes.json'), 'utf8'));
const base = 'http://127.0.0.1:13242';
const shots = path.resolve(__dirname, '../../docs/platform/reports/DD2a-shots');
fs.mkdirSync(shots, {recursive:true});

const cases = [
  {id:'replenishment', href:'/supply?tab=replenishment', roles:['head','buyer'],
    selector:'.explain-value', metric:'quantity', path:['warehouse','supplier','category','sku','day'], filter:true},
  {id:'warehouse', href:'/supply?tab=warehouse', roles:['head','buyer'],
    selector:'.explain-value', metric:'stock', path:['warehouse','supplier','category','sku','day'], filter:true},
  {id:'ads', href:'/sales?tab=ads&marketing=campaigns&period=2026-10&provider=wb', roles:['head','manager'],
    selector:'button.explain-value[aria-label$="Заказы"]', metric:'orders', path:['provider','campaign','sku','day'], filter:true},
  {id:'products', href:'/products', roles:['head','manager','buyer'],
    selector:'button.explain-value[aria-label$="Остаток"]', metric:'stock', path:['category','sku','offer','provider'], filter:true},
  {id:'quote', href:`/new-products?kind=idea&selected=${fixture.quote}`, roles:['head'],
    selector:'.pp2 .explain-value', metric:'tco_batch', path:['idea','supplier']},
  {id:'committee', href:`/new-products?tab=committee&item=${fixture.item}`, roles:['head'],
    selector:'.ak12-stack .explain-value', metric:'score', path:['idea','criterion']},
  {id:'launch', href:`/new-products?tab=committee&launch=${fixture.plan}`, roles:['head'],
    selector:'.ak3-budget-line .explain-value', metric:'actual', path:['idea','article'], filter:true},
  {id:'cash', href:'/finance/calendar?month=2026-10', roles:['head'],
    selector:'.explain-value', metric:'funding_gap', path:['account','day','movement'], filter:true},
  {id:'unit', href:'/finance/unit?month=2026-10', roles:['head'],
    selector:'[data-screen-block="scenarios"] .explain-value', metric:'profit', path:['provider','sku','scenario']},
];
Object.assign(process.env, {
  BASE:base, HEAD_LOGIN:'dd2a-head', MANAGER_LOGIN:'dd2a-manager', BUYER_LOGIN:'dd2a-buyer',
  HEAD_PASSWORD:'DD2a-local-fixture', MANAGER_PASSWORD:'DD2a-local-fixture', BUYER_PASSWORD:'DD2a-local-fixture',
  ROLES:'head,manager,buyer', WIDTHS:'1440,390', THEMES:'light,dark', ROUTES:cases[0].href,
  MAX_TABS:'0', MATRIX:'0', REDUCED_MOTION:'reduce', OUT:path.join(work, 'sweep'),
  CHECKS:'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  EVIDENCE:'none',
});
const wired = new WeakSet(), states = new Set(), failures = [], receipts = new WeakMap();

function receipt(page) {
  return page.waitForResponse(result => new URL(result.url()).pathname === '/api/v3/explain', {timeout:7000});
}

async function decode(result) {
  assert.ok(result.ok(), `${result.status()} ${await result.text()}`);
  const data = await result.json();
  assert.ok(data.label, 'The API returned an explanation');
  return data;
}

async function open(page, scenario) {
  const candidates = page.locator(scenario.selector).filter({visible:true});
  await candidates.first().waitFor({timeout:7000});
  for (let index = 0; index < await candidates.count(); index++) {
    const target = candidates.nth(index);
    const name = await target.getAttribute('aria-label');
    if (!name && scenario.id === 'ads') continue;
    const [result] = await Promise.all([receipt(page), target.click()]);
    const panel = page.getByRole('dialog', {name:'Почему так'});
    const data = await decode(result);
    const requested = result.request().postDataJSON();
    if (!data.hidden && requested.metric === scenario.metric && (data.breakdown || !scenario.path.length)) {
      await panel.getByRole('heading', {name:'Как посчитано'}).waitFor({timeout:7000});
      return {panel, data};
    }
    await page.keyboard.press('Escape');
    await panel.waitFor({state:'hidden'});
  }
  throw new Error('A populated explanation trigger for ' + scenario.metric + ' was not found');
}

async function onState({page, role, theme, width, route}) {
  const scenario = cases.find(value => value.href === route);
  if (!scenario) return;
  if (!wired.has(page)) {
    wired.add(page);
    await page.route('**/api/v3/explain', async request => {
      const result = await request.fetch({maxRedirects:0, headers:{...request.request().headers(), origin:base}});
      const list = receipts.get(page) || [];
      list.push(result.status());
      receipts.set(page, list);
      await request.fulfill({response:result});
    });
  }
  const name = [role, theme, width, scenario.id].join('-');
  if (states.has(name)) return;
  states.add(name);
  try {
    if (scenario.id === 'quote') {
      await page.getByRole('button', {name:'Сравнение и выбор', exact:true}).click({timeout:7000});
    }
    const opened = await open(page, scenario);
    let {data} = opened;
    const {panel} = opened;
    for (const dimension of scenario.path) {
      assert.equal(data.breakdown?.dimension, dimension);
      const item = data.breakdown.items.find(row => row.value !== null) ?? data.breakdown.items[0];
      assert.ok(item, 'The selected breakdown has entries');
      const target = panel.getByRole('button').filter({hasText:item.label}).first();
      [data] = await Promise.all([receipt(page).then(decode), target.click({timeout:7000})]);
    }
    assert.ok(data.rows?.total, 'The last level lists evidence');
    await panel.getByRole('heading', {name:'Исходные записи'}).waitFor({timeout:7000});
    await page.screenshot({path:path.join(shots, name+'.png'), animations:'disabled'});
    await page.keyboard.press('Escape');
    await panel.waitFor({state:'hidden'});
    if (scenario.filter) {
      const filter = page.getByRole('checkbox', {name:'Только требующие внимания'}).filter({visible:true}).first();
      const refreshed = scenario.id === 'products' ? page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/v3/products' &&
        new URL(response.url()).searchParams.get('only_attention') === 'true', {timeout:7000}) : Promise.resolve();
      await Promise.all([refreshed, filter.check({timeout:7000})]);
      assert.ok(await filter.isChecked());
      await page.screenshot({path:path.join(shots, name+'-filter.png'), animations:'disabled'});
      await filter.uncheck();
    }
    process.stdout.write(`DD2a passed ${name}\n`);
  } catch (error) {
    failures.push({name, error:String(error)});
    process.stdout.write(`DD2a failed ${name} ${String(error).split('\n')[0]}\n`);
    await page.screenshot({path:path.join(shots, name+'-failed.png'), animations:'disabled'}).catch(() => {});
    await page.keyboard.press('Escape').catch(() => {});
  } finally {
    fs.writeFileSync(path.join(work, 'browser-flows.json'), JSON.stringify({states:[...states], failures}, null, 2));
  }
}

require('./sweep.cjs').main({
  onState,
  routesForRole: role => cases.filter(scenario => scenario.roles.includes(role)).map(scenario => scenario.href),
}).then(() => {
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep', 'defects.json'), 'utf8'));
  if (failures.length || defects.length || states.size !== cases.reduce((n, item) => n + item.roles.length*4, 0)) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
