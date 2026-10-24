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
 await page.getByRole('button',{name:'Внести цену',exact:true}).click();
 await page.getByLabel('Цена конкурента, ₽',{exact:true}).fill('100');await page.getByLabel('Наша цена для покупателя, ₽ (если проверена)').fill('250');
 await page.getByRole('button',{name:'Сохранить наблюдение'}).click();
 await expect(page.getByText(/отклонение нашей цены за единицу: 25.0/)).toBeVisible();
 await expect(page.getByText(/Ориентир при объёме нашей упаковки/)).toContainText('200');
 await page.getByRole('button',{name:'История',exact:true}).click();await expect(page.getByRole('heading',{name:'История наблюдений'})).toBeVisible();
 await expect(page.getByRole('columnheader',{name:'Наша цена покупателя'})).toBeVisible();await overflow(page);
});
test('manual floor blocks an unsafe Yandex recommendation and has versioned edits',async({page})=>{
 await login(page);await page.getByRole('combobox',{name:'Площадка',exact:true}).selectOption('ym');await page.getByRole('button',{name:'Сравнить',exact:true}).click();
 await page.getByRole('button',{name:'Настроить допустимую цену'}).click();await page.getByLabel('Минимальная цена продавца за нашу упаковку, ₽').fill('470');
 await page.getByLabel('Основание расчёта').fill('Проверены себестоимость, комиссия и логистика');await page.getByRole('button',{name:'Сохранить порог'}).click();
 await expect(page.getByRole('dialog').getByText('Ориентир ниже допустимой цены',{exact:true})).toBeVisible();await overflow(page);
});
