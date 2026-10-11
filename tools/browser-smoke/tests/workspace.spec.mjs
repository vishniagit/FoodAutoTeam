import {test,expect} from '@playwright/test';

test('production shell, role gates, manual sources and PWA on a fresh synthetic database',async({page,request},testInfo)=>{
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/legacy');
  await page.getByRole('button',{name:'Открыть рабочее пространство'}).click();
  await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
  const mobile=testInfo.project.name==='mobile';
  async function navigate(name){
    if(mobile)await page.getByRole('button',{name:'Открыть меню',exact:true}).click();
    await page.getByRole('textbox',{name:'Поиск раздела'}).fill(name);
    await page.getByRole('button',{name,exact:true}).click();
  }
  const writes=[];
  page.on('request',request=>{if(request.url().includes('/api/')&&!['GET','HEAD','OPTIONS'].includes(request.method()))writes.push(request.url());});
  await navigate('Условия поставщиков по SKU');
  await expect(page.getByRole('heading',{name:'Поставщики конкретного товара'})).toBeVisible();
  await expect(page.getByText('Поставщик не выбран. Первый результат не выбирается автоматически.')).toBeVisible();
  await navigate('Маппинг финансовых статей');
  await expect(page.getByRole('heading',{name:'Версии финансового маппинга'})).toBeVisible();
  await expect(page.getByLabel('Ручная площадка маппинга')).toHaveValue('');
  await navigate('Вопросы и диалоги покупателей');
  await expect(page.getByRole('heading',{name:'Вопросы и диалоги покупателей',level:2})).toBeVisible();
  await page.getByRole('button',{name:'Подготовить новое обращение',exact:true}).click();
  await expect(page.getByRole('combobox',{name:'Вид обращения',exact:true})).toHaveValue('');
  await expect(page.getByRole('combobox',{name:'Основание SLA',exact:true})).toHaveValue('unknown');
  await navigate('Планы отгрузок и приёмка');
  await page.getByRole('button',{name:'Выбрать ST-001 · Гранола с миндалём',exact:true}).click();
  await page.getByRole('button',{name:'Новый ручной план',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Новый внутренний план'})).toBeVisible();
  await expect(page.getByRole('combobox',{name:'Площадка',exact:true})).toHaveValue('');
  await expect(page.getByRole('textbox',{name:'Склад назначения',exact:true})).toHaveValue('');
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
  expect(writes).toEqual([]);
  const manifest=await request.get('/manifest.webmanifest');
  expect(manifest.ok()).toBeTruthy();
  expect((await manifest.json()).display).toBe('standalone');
  const sw=await request.get('/sw.js');
  expect(sw.ok()).toBeTruthy();
  expect(sw.headers()['cache-control']).toContain('no-store');
  await page.getByLabel('Демонстрационная роль').selectOption('buyer');
  await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();
  if(mobile)await page.getByRole('button',{name:'Открыть меню',exact:true}).click();
  await expect(page.getByRole('button',{name:'Маппинг финансовых статей',exact:true})).toHaveCount(0);
  expect(errors).toEqual([]);
});
