import {test,expect} from '@playwright/test';

const task={id:'task-a',title:'Проверить склад',status:'open',status_name:'Открыта',priority:'high',role:'buyer',role_name:'Закупщик',source:'manual',source_name:'Вручную',automatic:false,due_at:'2026-10-16T12:00:00Z',created_at:'2026-10-14T09:00:00Z',bucket:'week',overdue_days:0,product:null,href:null,link_label:null,assignee_name:'Анна Иванова',progress:{done:1,total:3,next:'Согласовать количество'},version:4,can_update:true,next:'in_progress'};

for(const writable of [true,false])test(`task board supports search and filters with ${writable?'editing':'read-only'} access`,async({page})=>{
 const errors=[],writes=[];
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/api/**',route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(request.method()!=='GET'){writes.push(path);return route.abort();}
  const data=path==='/api/me'?{roles:[writable?'head':'buyer'],permissions:['tasks.read',...(writable?['tasks.write']:[])],role_names:{head:'Руководитель',buyer:'Закупщик'},demo:false}:path==='/api/v2/tasks'?{items:[task,{...task,id:'task-b',title:'Согласовать макет',status:'in_progress',status_name:'В работе',assignee_name:'Мария Петрова',next:'waiting'}],closed:false,more:false,closed_days:30,buckets:{overdue:0,today:0,week:2,later:0},roles:[],sources:[{key:'manual',name:'Вручную',count:2}]}:{items:[],rows:[]};
  return route.fulfill({json:data});
 });
 await page.goto('/tasks');
 await expect(page.getByRole('heading',{name:writable?'Задачи команды':'Мои задачи',exact:true})).toBeVisible();
 const queue=page.getByRole('region',{name:'Очередь задач',exact:true});
 await expect(queue).toHaveAttribute('data-layout','board');
 await expect(queue.getByRole('listitem')).toHaveCount(2);
 await expect(queue.getByRole('progressbar').first()).toHaveAttribute('aria-valuenow','1');
 await expect(queue.getByRole('progressbar').first()).toHaveAttribute('aria-valuemax','3');
 await expect(queue.getByRole('listitem').first()).toContainText('Согласовать количество');
 await expect(queue.getByRole('region',{name:'В работе',exact:true})).toContainText('Согласовать макет');
 await page.getByRole('textbox',{name:'Поиск',exact:true}).fill('Мария');
 await expect(queue.getByRole('listitem')).toHaveCount(1);
 await page.getByRole('button',{name:'Очистить поиск: Поиск',exact:true}).click();
 await expect(queue.getByRole('listitem')).toHaveCount(2);
 await page.getByRole('button',{name:'Фильтры',exact:true}).click();
 await page.getByRole('combobox',{name:'Статус',exact:true}).selectOption('waiting');
 await expect(page.getByText('Задач с такими условиями нет',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Сбросить фильтры',exact:true}).click();
 await expect(queue.getByRole('listitem')).toHaveCount(2);
 if(writable)await queue.getByRole('checkbox',{name:'Выбрать: Проверить склад',exact:true}).check();
 else{await expect(queue.getByRole('checkbox')).toHaveCount(0);await expect(page.getByRole('button',{name:'Создать задачу',exact:true})).toHaveCount(0);}
 await page.getByRole('button',{name:'Список',exact:true}).click();
 await expect(queue).toHaveAttribute('data-layout','list');
 if(writable)await expect(queue.getByRole('checkbox',{name:'Выбрать: Проверить склад',exact:true})).toBeChecked();
 await page.getByRole('button',{name:'Карточки',exact:true}).click();
 await expect(queue).toHaveAttribute('data-layout','cards');
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(errors).toEqual([]);expect(writes).toEqual([]);
});
