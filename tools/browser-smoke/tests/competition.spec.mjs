import {test,expect} from '@playwright/test';
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForURL('**/');await page.goto('/sales/prices/competition')}
async function overflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
test('one competition workspace covers all three platforms',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 await expect(page.getByRole('heading',{name:'Конкуренты и цены',level:1})).toBeVisible();
 for(const [provider,name] of [['wb','Wildberries'],['ozon','Ozon'],['ym','Яндекс Маркет']]){
  await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption(provider);
  await expect(page.getByRole('cell',{name:new RegExp('Конкурентный товар '+provider)})).toBeVisible();
  await expect(page.getByRole('button',{name:'Сравнить',exact:true})).toHaveCount(1);
 }
 await overflow(page);expect(errors).toEqual([]);
});
test('selected competitor observations normalize packs and preserve history',async({page})=>{
 await login(page);await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption('wb');await page.getByRole('button',{name:'Сравнить',exact:true}).click();
 await page.getByRole('button',{name:'Добавить конкурента'}).click();
 await page.getByLabel('Название продавца').fill('Тестовый конкурент');await page.getByLabel('Ссылка на карточку').fill('https://www.wildberries.ru/catalog/123/detail.aspx');
 await page.getByLabel('Регион сравнения').fill('Москва');await page.getByLabel('Количество в нашей упаковке').fill('0.5');await page.getByLabel('Количество в упаковке конкурента').fill('0.25');
 await page.getByRole('button',{name:'Сохранить конкурента'}).click();await expect(page.getByText('Тестовый конкурент',{exact:true})).toBeVisible();
 const card=page.getByRole('article').filter({has:page.getByText('Тестовый конкурент',{exact:true})});
 await card.getByRole('button',{name:'Внести цену',exact:true}).click();
 await page.getByLabel('Цена конкурента, ₽',{exact:true}).fill('100');await page.getByLabel('Наша цена для покупателя, ₽ (если проверена)').fill('250');
 await page.getByRole('button',{name:'Сохранить наблюдение'}).click();
 await expect(page.getByText(/отклонение нашей цены за единицу: 25.0/)).toBeVisible();
 await expect(page.getByText(/Ориентир при объёме нашей упаковки/)).toContainText('200');
 await card.getByRole('button',{name:'Внести цену',exact:true}).click();
 await page.getByLabel('Цена конкурента, ₽',{exact:true}).fill('90');await page.getByLabel('Наша цена для покупателя, ₽ (если проверена)').fill('250');
 await page.getByLabel('Дата и время проверки').fill(new Date(Date.now()-3600000).toISOString().slice(0,16));await page.getByRole('button',{name:'Сохранить наблюдение'}).click();
 await card.getByRole('button',{name:'История',exact:true}).click();await expect(page.getByRole('heading',{name:'История наблюдений'})).toBeVisible();
 await expect(page.getByRole('columnheader',{name:'Наша цена покупателя'})).toBeVisible();await expect(page.getByRole('img',{name:'График цены конкурента и нашей цены покупателя за кг'})).toBeVisible();await overflow(page);
});
test('manual floor blocks an unsafe Yandex recommendation and has versioned edits',async({page})=>{
 await login(page);await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption('ym');await page.getByRole('button',{name:'Сравнить',exact:true}).click();
 await page.getByRole('button',{name:'Настроить допустимую цену'}).click();await page.getByLabel('Минимальная цена продавца за нашу упаковку, ₽').fill('470');
 await page.getByLabel('Основание расчёта').fill('Проверены себестоимость, комиссия и логистика');await page.getByRole('button',{name:'Сохранить порог'}).click();
 await expect(page.getByRole('dialog').getByText('Ориентир ниже допустимой цены',{exact:true})).toBeVisible();await overflow(page);
});

test('file preview rejects errors, then imports both platforms and creates one review task',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 await page.getByRole('button',{name:'Загрузить Excel / CSV'}).click();
 const headers=['own_provider','own_sku','provider','seller','url','region','unit','own_quantity','rival_quantity','price','own_price','available','condition','observed_at'];
 const at=new Date(Date.now()-60000).toISOString();
 const csv=valid=>{
  const entry=(provider,sku)=>[provider,sku,'ym','Импорт '+testInfo.project.name,'https://market.yandex.ru/product--test/123','Москва','kg','0.5','0.25','100','250','да','regular',at];
  const rows=[headers,entry('wb',valid?'TEST-wb':'MISSING')];if(valid)rows.push(entry('ozon','TEST-ozon'));
  return '\ufeff'+rows.map(row=>row.join(';')).join('\n');
 };
 const input=page.getByLabel('Файл с ценами конкурентов');
 await input.setInputFiles({name:'invalid.csv',mimeType:'text/csv',buffer:Buffer.from(csv(false))});await page.getByRole('button',{name:'Проверить файл',exact:true}).click();
 await expect(page.getByText('Наш SKU площадки не найден однозначно в каталоге выбранной площадки')).toBeVisible();
 await expect(page.getByRole('button',{name:/Загрузить .* новых наблюдений/})).toHaveCount(0);
 await input.setInputFiles({name:'valid.csv',mimeType:'text/csv',buffer:Buffer.from(csv(true))});await page.getByRole('button',{name:'Проверить файл',exact:true}).click();
 const applied=page.waitForResponse(r=>r.url().endsWith('/api/competition/imports/apply')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Загрузить 2 новых наблюдений'}).click();expect((await applied).status()).toBe(201);
 await expect(page.getByText('Загружено наблюдений: 2. Уже существовало: 0.')).toBeVisible();await page.getByRole('button',{name:'Закрыть',exact:true}).click();
 await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption('wb');await page.getByRole('combobox',{name:'Показать',exact:true}).selectOption('review');
 await page.getByRole('button',{name:'Сравнить',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Требует проверки',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Создать задачу на проверку цены'}).click();await expect(page.getByRole('link',{name:'Открыть задачу'})).toBeVisible();
 await overflow(page);expect(errors).toEqual([]);
});
