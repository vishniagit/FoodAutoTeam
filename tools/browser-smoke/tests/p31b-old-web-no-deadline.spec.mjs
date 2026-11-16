import {test,expect} from '@playwright/test';

const dated={id:'dated',title:'Проверить поставку со сроком',status:'open',status_name:'Открыта',priority:'normal',role:'buyer',role_name:'Закупщик',source:'manual',source_name:'Вручную',automatic:false,due_at:'2099-10-16T12:00:00Z',created_at:'2026-10-14T09:00:00Z',bucket:'later',overdue_days:0,product:null,href:null,link_label:null,assignee_name:'Анна',version:4,can_update:true,next:'in_progress'};
const undated={...dated,id:'undated',title:'План без даты',due_at:null,bucket:null,priority:'high'};

for(const role of ['head','marketplace_manager','designer'])test(`${role}: tasks without deadlines in the queue, My Day, calendar and detail`,async({page})=>{
 const errors=[],unexpected=[];
 page.on('pageerror',error=>errors.push(error.message));
 // Every API response is synthetic. Never forward a request to the real API.
 await page.route('**/*',route=>{
  const request=route.request(),url=new URL(request.url()),path=url.pathname;
  if(url.origin!=='http://127.0.0.1:13184'){unexpected.push(url.origin);return route.abort();}
  if(!path.startsWith('/api/'))return route.continue();
  if(request.method()!=='GET'){unexpected.push(request.method()+' '+path);return route.abort();}
  const data=path==='/api/me'?{roles:[role],permissions:['tasks.read','tasks.write'],role_names:{[role]:'Проверочная роль'},demo:false}
   :path==='/api/v2/tasks'?{items:url.searchParams.get('closed')==='true'?[]:[undated,dated],closed:false,total:2,more:false,closed_days:30,buckets:{overdue:0,today:0,week:0,later:1},roles:[],sources:[]}
   :path==='/api/v2/tasks/undated'?{...undated,due_on:null,can_reschedule:true,assignee_id:null,assignees:[],history:[],related:[],object_ref:null,checklist:[],checklist_fixed:false,context:null}
   :path==='/api/v2/tasks/undated/time'?{items:[],total:0,scope:'all',can_add:false}
   :path==='/api/v2/me/day'?{approvals:[],tasks:[undated,dated],signals:[],decisions:[],generated_at:'2026-11-16T12:00:00Z',kpis:[],integrations:[]}
   :path==='/api/v2/ai/status'?{provider_ready:false,configurable:false,tasks:[]}
   :{items:[],rows:[],hidden_modules:[]};
  return route.fulfill({json:data});
 });
 await page.goto('/tasks?layout=list');
 const queue=page.getByRole('region',{name:'Очередь задач',exact:true});
 await expect(queue.getByRole('listitem')).toHaveCount(2);
 await expect(queue.getByRole('listitem').first()).toContainText(dated.title);
 const row=queue.getByRole('listitem').last();
 await expect(row).toContainText('План без даты');await expect(row).toContainText('Без срока');
 await expect(row.locator('[data-overdue="true"]')).toHaveCount(0);
 await expect(row.locator('time[datetime]')).toHaveCount(0);
 await page.goto('/');
 const nearest=page.locator('[data-ui="today-tasks"]');
 await expect(nearest.getByRole('listitem')).toHaveCount(2);
 await expect(nearest.getByRole('listitem').last()).toContainText('Без срока');
 await expect(nearest.getByRole('listitem').last()).toContainText('План без даты');
 await page.goto('/tasks/calendar');
 const unscheduled=page.getByRole('region',{name:'Задачи без срока',exact:true});
 await expect(unscheduled.getByRole('link',{name:/План без даты/})).toBeVisible();
 await expect(page.getByRole('region',{name:'Задачи по датам'}).getByText('План без даты')).toHaveCount(0);
 await expect(unscheduled.locator('time')).toHaveCount(0);
 await page.getByRole('button',{name:'Неделя',exact:true}).click();
 await expect(unscheduled.getByRole('link',{name:/План без даты/})).toBeVisible();
 await unscheduled.getByRole('link',{name:/План без даты/}).click();
 await expect(page.getByRole('heading',{name:'План без даты',exact:true})).toBeVisible();
 await expect(page.getByText('Без срока',{exact:true}).first()).toBeVisible();
 await page.getByRole('button',{name:'Перенести срок',exact:true}).click();
 await expect(page.getByRole('dialog').getByLabel('Новый срок')).toHaveValue(/^\d{4}-\d{2}-\d{2}$/);
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(errors).toEqual([]);expect(unexpected).toEqual([]);
});
