import {test,expect} from '@playwright/test';
// Task and product screens on the synthetic database: each test makes its own data.
const origin='http://127.0.0.1:3001';
const unique=()=>String(Date.now()).slice(-7)+String(Math.floor(Math.random()*90+10));
const ean=()=>{const d=('460'+String(Date.now()).slice(-9)).split('').map(Number);const sum=d.reduce((s,x,i)=>s+x*(i%2?3:1),0);return d.join('')+((10-sum%10)%10);};
async function login(page){await page.goto('/login');await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await expect(page.getByRole('heading',{name:'Мой день',exact:true})).toBeVisible();}
async function send(page,url,data){const r=await page.request.post('/api'+url,{data,headers:{Origin:origin}});expect(r.ok(),await r.text()).toBe(true);return r.json();}
async function noScroll(page){await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);}

test('task page: move the due date, add and tick a step',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const task=await send(page,'/tasks',{title:'Подготовить отгрузку '+unique(),role:'logistician',due_days:2});
 await page.goto('/tasks/'+task.id);
 await page.getByRole('button',{name:'Через неделю',exact:true}).click();
 await expect(page.getByText(/^Срок перенесён на /)).toBeVisible();
 await page.getByRole('textbox',{name:'Новый шаг'}).fill('Собрать коробки');
 await page.getByRole('button',{name:'Добавить',exact:true}).click();
 const step=page.getByRole('checkbox',{name:'Собрать коробки'});
 await expect(step).not.toBeChecked();await step.check();
 await expect(page.getByText('· 1 из 1')).toBeVisible();await expect(step).toBeChecked();
 await noScroll(page);expect(errors).toEqual([]);
});

test('recurring task: created with steps, then stopped',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const title='Сверить остатки '+unique();
 await page.goto('/tasks/recurring');
 await page.getByRole('button',{name:'Новая повторяющаяся задача',exact:true}).click();
 const dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Что сделать'}).fill(title);
 await dialog.getByRole('combobox',{name:'Повторять'}).selectOption('month');
 await dialog.getByRole('textbox',{name:/Шаги/}).fill('Сверить остатки\nОтправить закупщику');
 await dialog.getByRole('button',{name:'Создать',exact:true}).click();
 const row=page.getByRole('listitem').filter({hasText:title});
 await expect(row).toContainText('каждый месяц');await expect(row).toContainText('шагов: 2');
 await row.getByRole('button',{name:'Остановить',exact:true}).click();
 await expect(row).toContainText('Остановлена');
 await noScroll(page);expect(errors).toEqual([]);
});

test('product data and cost: filled with suggestions and pasted from a table',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const id=unique(),code='T'+id,name='Тестовое печенье '+id;
 await send(page,'/catalog',{code,name,category:'Без категории',brand:'',price:'100',cost:'0',channels:[]});
 await page.goto('/products/fill');
 const row=page.getByRole('listitem').filter({hasText:name});
 await row.getByRole('textbox',{name:'Штрихкод EAN-13'}).fill(ean());
 await row.getByRole('combobox',{name:'Категория'}).fill('Печенье');
 await row.getByRole('combobox',{name:'Бренд'}).fill('ТЕСТ');
 await row.getByRole('button',{name:'Сохранить',exact:true}).click();
 await expect(page.getByRole('listitem').filter({hasText:name})).toHaveCount(0);
 await page.goto('/products/costs');
 await page.getByRole('textbox',{name:/Строки «артикул — себестоимость»/}).fill(code+'\t12,5');
 await expect(page.getByText('Найдено товаров: 1')).toBeVisible();
 await page.getByRole('button',{name:'Подставить в список',exact:true}).click();
 await page.getByRole('button',{name:'Сохранить изменённые · 1',exact:true}).click();
 await expect(page.getByText('Сохранено: 1',{exact:true})).toBeVisible();
 await noScroll(page);expect(errors).toEqual([]);
});

test('new product: idea through committee and launch request to a draft with its checklist',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const id=unique(),title='Пастила тест '+id;
 await page.goto('/products/new');
 await page.getByRole('button',{name:'Новая идея',exact:true}).click();
 let dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Название'}).fill(title);
 await dialog.getByRole('textbox',{name:'Концепция'}).fill('Яблочная пастила без сахара');
 await dialog.getByRole('textbox',{name:/Ожидаемая цена/}).fill('300');
 await dialog.getByRole('textbox',{name:/Ожидаемая себестоимость/}).fill('90');
 await dialog.getByRole('button',{name:'Создать идею',exact:true}).click();
 const row=page.getByRole('listitem').filter({hasText:title});
 await expect(row).toContainText('Дальше: Отправить на комитет');
 await row.getByRole('button',{name:'На комитет',exact:true}).click();
 await expect(row).toContainText('Дальше: Решение руководителя');
 await row.getByRole('button',{name:'Утвердить',exact:true}).click();
 await page.getByRole('dialog').getByRole('button',{name:'Утвердить',exact:true}).click();
 await expect(row).toContainText('Дальше: Подготовить заявку на запуск');
 await row.getByRole('button',{name:'Заявка на запуск',exact:true}).click();
 dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Внутренний код (артикул)'}).fill('P'+id);
 await dialog.getByRole('textbox',{name:'Категория'}).fill('Пастила');
 await dialog.getByRole('button',{name:'Отправить заявку',exact:true}).click();
 await expect(row).toContainText('Дальше: Одобрить заявку');
 await row.getByRole('button',{name:'Одобрить',exact:true}).click();
 await page.getByRole('dialog').getByRole('button',{name:'Одобрить',exact:true}).click();
 await expect(row).toContainText('Дальше: Создать черновик товара');
 await row.getByRole('button',{name:'Создать черновик товара',exact:true}).click();
 await page.getByRole('dialog').getByRole('button',{name:'Создать черновик',exact:true}).click();
 await expect(row).toContainText('Готовим к запуску');await expect(row).toContainText(/Готово \d из 7/);
 await expect(row.getByRole('link',{name:'Карточка товара',exact:true})).toBeVisible();
 await noScroll(page);expect(errors).toEqual([]);
});

test('idea registry: recalculate a low-margin idea, then send it to the committee',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const title='Мармелад тест '+unique();
 await send(page,'/ideas',{title,concept:'Жевательный мармелад на соке',price:'200',cost:'120'});
 await page.goto('/products/ideas');
 await page.getByRole('searchbox',{name:'Поиск по идеям'}).fill(title);
 const row=page.getByRole('listitem').filter({hasText:title});
 await expect(row).toContainText('Маржа 10 % (порог 20 %)');
 await expect(row.getByRole('button',{name:'На комитет',exact:true})).toBeDisabled();
 await row.getByRole('button',{name:'Пересчитать',exact:true}).click();
 const dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Себестоимость, ₽'}).fill('80');
 await expect(dialog.getByText('Маржа 30 % — можно отправлять на комитет')).toBeVisible();
 await dialog.getByRole('combobox',{name:/Рост спроса/}).selectOption('8');
 await expect(dialog.getByText('Итоговая оценка: 20')).toBeVisible();
 await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();
 await expect(row).toContainText('Оценка 20');
 await row.getByRole('button',{name:'На комитет',exact:true}).click();
 await expect(row).toContainText('На комитете');
 await noScroll(page);expect(errors).toEqual([]);
});

test('samples: request for a product, ship, receive, evaluate and accept',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const id=unique(),name='Образец печенья '+id;
 const product=await send(page,'/catalog',{code:'S'+id,name,category:'Печенье',brand:'',price:'100',cost:'40',channels:[]});
 await send(page,'/suppliers',{name:'Поставщик образцов '+id,country:'Россия'});
 await page.goto('/products/samples?sku='+product.id);
 await expect(page.getByText('Образцы товара '+name)).toBeVisible();
 await page.getByRole('button',{name:'Запросить образец',exact:true}).click();
 const dialog=page.getByRole('dialog');
 await dialog.getByRole('combobox',{name:'Поставщик'}).selectOption({label:'Поставщик образцов '+id});
 await dialog.getByRole('textbox',{name:/Что проверить/}).fill('Вкус\nУпаковка');
 await dialog.getByRole('button',{name:'Запросить',exact:true}).click();
 const row=page.getByRole('listitem').filter({hasText:name});
 await expect(row).toContainText('Запрошен');
 await row.getByRole('button',{name:'Отправлен',exact:true}).click();
 await dialog.getByRole('textbox',{name:/Трек-номер/}).fill('СДЭК 123');
 await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();
 await expect(row).toContainText('Трек: СДЭК 123');
 await row.getByRole('button',{name:'Получен',exact:true}).click();
 await row.getByRole('button',{name:'Оценить',exact:true}).click();
 for(const box of await dialog.getByRole('textbox',{name:'Что заметили'}).all())await box.fill('Без замечаний');
 await dialog.getByRole('textbox',{name:'Итог для продакта'}).fill('Подходит для запуска');
 await dialog.getByRole('button',{name:'Сохранить оценку',exact:true}).click();
 await expect(row).toContainText('Оценка 4 из 5');
 await row.getByRole('button',{name:'Принять',exact:true}).click();
 await dialog.getByRole('textbox',{name:'Почему подходит'}).fill('Вкус и упаковка в норме');
 await dialog.getByRole('button',{name:'Принять',exact:true}).click();
 await page.getByRole('button',{name:/^Приняты/}).click();
 await expect(row).toContainText('Решение: Вкус и упаковка в норме');
 await noScroll(page);expect(errors).toEqual([]);
});

test('suppliers: add one, move it along, enter a quote in dollars and change terms',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const id=unique(),name='Фабрика '+id;
 await send(page,'/catalog',{code:'Q'+id,name:'Вафли '+id,category:'Вафли',brand:'',price:'100',cost:'40',channels:[]});
 await page.goto('/supply/suppliers');
 await page.getByRole('button',{name:'Новый поставщик',exact:true}).click();
 const dialog=page.getByRole('dialog');
 await dialog.getByRole('textbox',{name:'Название'}).fill(name);
 await dialog.getByRole('button',{name:'Добавить',exact:true}).click();
 const row=page.getByRole('listitem').filter({hasText:name});
 await expect(row).toContainText('Найден');
 await row.getByRole('button',{name:'Запрос КП отправлен',exact:true}).click();
 await expect(row).toContainText('Запрос КП');
 await row.getByRole('button',{name:'Добавить КП',exact:true}).click();
 await dialog.getByRole('combobox',{name:'Товар'}).selectOption({label:'Вафли '+id+' · Q'+id});
 await dialog.getByRole('spinbutton',{name:'Партия, шт.'}).fill('100');
 await dialog.getByRole('textbox',{name:'Цена за ед.'}).fill('2,5');
 await dialog.getByRole('combobox',{name:'Валюта'}).selectOption('USD');
 await dialog.getByRole('textbox',{name:/^Курс, ₽/}).fill('90');
 await dialog.getByRole('textbox',{name:'Доставка за партию, ₽'}).fill('1000');
 await dialog.getByRole('textbox',{name:'Откуда предложение'}).fill('Письмо поставщика');
 await expect(dialog.getByText('Полная стоимость единицы: 235 ₽')).toBeVisible();
 await dialog.getByRole('button',{name:'Сохранить предложение',exact:true}).click();
 await expect(row).toContainText('Предложений: 1');
 await row.getByText(/^Предложения ·/).click();
 await expect(row.getByRole('cell',{name:/235 ₽/})).toBeVisible();
 await row.getByRole('button',{name:'Условия',exact:true}).click();
 await dialog.getByRole('spinbutton',{name:'Мин. партия, шт.'}).fill('200');
 await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();
 await expect(row).toContainText('Мин. партия 200 шт.');
 await noScroll(page);expect(errors).toEqual([]);
});
