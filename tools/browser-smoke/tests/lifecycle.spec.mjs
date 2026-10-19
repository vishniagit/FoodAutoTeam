import {test,expect} from '@playwright/test';

async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible()}

test('operations centre: source checks, settings and current knowledge',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 await page.goto('/operations');await expect(page.getByRole('heading',{name:'Центр команды',exact:true})).toBeVisible();
 await page.getByRole('combobox',{name:'Показать направление',exact:true}).selectOption('orders');
 await expect(page.getByText(/Страница 1 · всего/)).toBeVisible();
 await page.getByText('Автоматизация внутренних задач',{exact:true}).click();
 await expect(page.getByRole('button',{name:'Проверить сейчас',exact:true})).toBeDisabled();
 await page.getByLabel('Вопрос или тема',{exact:true}).fill('приёмка образцов');
 await Promise.all([page.waitForResponse(r=>r.url().includes('/knowledge/search?')&&r.status()===200),page.getByRole('button',{name:'Найти регламент',exact:true}).click()]);
 await expect(page.getByText('Ищем в базе знаний…',{exact:true})).toHaveCount(0);
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:testInfo.outputPath('operations.png'),fullPage:true});expect(errors).toEqual([]);
});

test('B2B product linked to real test CRM, source-backed stage and saved history',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const fixture=await page.evaluate(async suffix=>{
  const post=async(path,body)=>{const response=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!response.ok)throw Error(path+': '+response.status);return response.json()};
  const customer=await post('/crm/customers',{name:'Кофейни '+suffix});
  const deal=await post('/crm/deals',{customer_id:customer.id,title:'Листинг '+suffix,amount:'1000',owner_role:'marketplace_manager',expected_on:'2026-12-01'});
  return {customer:customer.name,deal:deal.id,title:'Листинг '+suffix};
 },testInfo.project.name+' '+Date.now());
 await page.goto('/sales/b2b');await page.getByRole('button',{name:'Связать товар со сделкой',exact:true}).click();
 const form=page.getByRole('dialog',{name:'Товар в сделке B2B'});
 await form.getByLabel('Поиск сделки',{exact:true}).fill(fixture.title);await form.getByRole('button',{name:'Найти сделку',exact:true}).click();
 await form.getByRole('combobox',{name:'Сделка',exact:true}).selectOption(fixture.deal);
 await form.getByRole('button',{name:'Выбрать товар',exact:true}).click();
 await form.getByRole('button',{name:/^Выбрать .+ · /}).first().click();
 await form.getByRole('textbox',{name:'Следующий шаг',exact:true}).fill('Согласовать дегустацию');await form.getByLabel('Срок следующего шага',{exact:true}).fill('2026-12-01');
 await form.getByRole('button',{name:'Сохранить результат',exact:true}).click();await expect(form).toHaveCount(0);await expect(page).toHaveURL(/track=/);
 await expect(page.getByText(fixture.customer+' · '+fixture.title,{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Зафиксировать результат',exact:true}).click();
 const decision=page.getByRole('dialog',{name:'Результат этапа B2B'});
 await decision.getByLabel('Основание результата',{exact:true}).fill('Протокол дегустации 12');await decision.getByLabel('Что подтверждено',{exact:true}).fill('Клиент принял образец');
 await decision.getByRole('textbox',{name:'Следующий шаг',exact:true}).fill('Согласовать условия поставки');
 await decision.getByRole('button',{name:'Сохранить результат',exact:true}).click();await expect(decision).toHaveCount(0);
 await page.getByText('История и основания',{exact:true}).click();await expect(page.getByText('Протокол дегустации 12 Клиент принял образец',{exact:true})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:testInfo.outputPath('b2b.png'),fullPage:true});expect(errors).toEqual([]);
});
