import {test,expect} from '@playwright/test';

test('research candidate → manufacturer → development dossier',async({page},testInfo)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:/^Сегодня|^Мой день$/,level:1})).toBeVisible();
 await page.goto('/products/discovery');
 await expect(page.getByRole('heading',{name:'Исследования и поиск',exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:'Найти с ИИ',exact:true})).toBeDisabled();
 await page.getByRole('button',{name:'Добавить источник',exact:true}).click();
 const source=page.getByRole('dialog',{name:'Добавить источник вручную'});
 const name='Фабрика гранолы '+testInfo.project.name+' '+Date.now();
 await source.getByLabel('Название производителя или продукта',{exact:true}).fill(name);
 await source.getByLabel('Публичная HTTPS-ссылка',{exact:true}).fill('https://factory.example/catalog');
 await source.getByLabel('Фрагмент источника',{exact:true}).fill('Производитель гранолы под СТМ, фасовка в дой-пак. Условия партии нужно уточнить.');
 await source.getByRole('button',{name:'Сохранить источник',exact:true}).click();
 await expect(source).toHaveCount(0);
 await expect(page.getByRole('heading',{name,exact:true}).last()).toBeVisible();
 await page.getByRole('checkbox',{name:'В сравнение'}).check();
 await expect(page.getByRole('table',{name:'Сравнение кандидатов · 1 из 5'})).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:testInfo.outputPath('research.png'),fullPage:true});
 await page.getByRole('button',{name:'Добавить в поставщики',exact:true}).click();
 const promote=page.getByRole('dialog',{name:'Передать производителя в работу'});
 await promote.getByLabel('Страна',{exact:true}).fill('Россия');
 await promote.getByLabel('Подтверждённый срок, дней',{exact:true}).fill('21');
 await promote.getByLabel('Минимальная партия, шт.',{exact:true}).fill('100');
 await promote.getByLabel('Кратность упаковки, шт.',{exact:true}).fill('10');
 await promote.getByLabel('Откуда подтверждены условия',{exact:true}).fill('Письмо производителя для изолированной проверки');
 await promote.getByRole('button',{name:'Передать в работу',exact:true}).click();
 await expect(promote).toHaveCount(0);
 await page.getByRole('link',{name:'Начать разработку',exact:true}).click();
 await page.getByRole('button',{name:'Создать досье выбранного кандидата',exact:true}).click();
 const dossier=page.getByRole('dialog',{name:'Новая разработка'});
 await dossier.getByLabel('Название разработки',{exact:true}).fill(name);
 await dossier.getByLabel('Ответственный',{exact:true}).fill('Продакт команды');
 await dossier.getByLabel('Техническое задание',{exact:true}).fill('Гранола без сахара в дой-паке. Критерии приёмки: вкус, состав, упаковка.');
 await dossier.getByRole('button',{name:'Сохранить досье',exact:true}).click();
 await expect(dossier).toHaveCount(0);
 await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Далее: Производитель',exact:true}).click();
 const advance=page.getByRole('dialog',{name:'Решение по этапу'});
 await advance.getByLabel('Основание решения',{exact:true}).fill('Бриф проверен командой');
 await advance.getByRole('button',{name:'Подтвердить этап',exact:true}).click();
 await expect(advance).toHaveCount(0);
 await expect(page.getByText('Свяжите товар из каталога или создайте его через запуск идеи')).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 await page.screenshot({path:testInfo.outputPath('development.png'),fullPage:true});
 expect(errors).toEqual([]);
});

test('AI search starts once on submit and focuses the saved result',async({page})=>{
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:/^Сегодня|^Мой день$/,level:1})).toBeVisible();
 const brief={mode:'manufacturers',query:'Производители гранолы под СТМ',category:'',geography:'Россия и ЕАЭС',requirements:[]};
 const run={id:'fixture-search',brief,status:'completed',progress:'Поиск завершён',version:2,created_at:new Date().toISOString(),error:null,reserved_cost:'10',estimated_cost:'2',sources:[],candidates:[]};
 let submissions=0;
 await page.route('**/api/v2/discovery**',async route=>{
  const request=route.request();let value;
  if(request.url().includes('/searches/')&&request.method()==='GET')value=run;
  else if(request.method()==='POST'){submissions++;value=run;}
  else value={settings:{configured:true,enabled:true,version:1,monthly_runs:100,monthly_budget:'1000',run_reserve:'10',can_configure:true,usage:{runs:0,reserved:'0',month:'2026-10'}},items:[],has_more:false,saved:[],can_write:true,can_promote:true};
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
 });
 await page.goto('/products/discovery');
 await page.getByLabel('Задание для поиска',{exact:true}).fill(brief.query);
 expect(submissions).toBe(0);
 await page.getByRole('button',{name:'Найти с ИИ',exact:true}).click();
 await expect(page).toHaveURL(/research=fixture-search/);
 await expect(page.getByRole('heading',{name:brief.query,exact:true})).toBeVisible();
 expect(submissions).toBe(1);
 await expect(page.getByRole('group').filter({has:page.getByText('Бриф и новый поиск',{exact:true})})).toHaveCount(1);
});

test('task and settings tools remain reachable after navigation simplification',async({page})=>{
 await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();
 await expect(page.getByRole('heading',{name:/^Сегодня|^Мой день$/,level:1})).toBeVisible();
 await page.goto('/tasks');
 await page.keyboard.press('Control+k');
 const search=page.getByRole('dialog',{name:'Поиск по рабочему пространству'});
 const field=search.getByRole('textbox',{name:'Товар, артикул, штрихкод или задача',exact:true});
 await field.fill('Шаблоны');
 await expect(search.getByRole('link',{name:'Шаблоны',exact:true})).toHaveAttribute('href','/tasks/templates');
 await field.fill('Автоматизация');
 await expect(search.getByRole('region',{name:'Служебные инструменты'}).getByRole('link',{name:/Автоматизация/})).toHaveAttribute('href','/tools/automation');
});
