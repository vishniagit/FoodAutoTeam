'use client';
import legacyStyles from '../features/workspace/LegacyWorkspace.module.css';
import {MobileWorkspaceNavigation} from './MobileWorkspaceNavigation';
import {PackagingAIWorkspace} from './PackagingAIWorkspace';
import {TeamTaskMessenger} from './TeamTaskMessenger';
import {NotificationCenter} from './NotificationCenter';
import { useEffect, useState, useCallback } from 'react';
import {useToastRegion} from '../ui/Toast';
import {CreateTaskDialog,AssignmentDialog} from './TaskDialogs';
import { api } from '../lib/api';
import {useWorkspaceCommonData} from '../lib/useWorkspaceCommonData';
import {pageRequirements} from '../lib/workspaceRequirements';
import type { User } from '../lib/types';
import {WorkspaceNavigation,workspaceGroups,navigationAllowed,groupForPage} from './WorkspaceNavigation';
import {WorkspaceSectionDirectory} from './WorkspaceSectionDirectory';
import {WorkflowContext} from './WorkflowContext';
import { ChangeReviewsWorkspace } from './ChangeReviewsWorkspace';
import { ReviewAnalysisWorkspace } from './ReviewAnalysisWorkspace';
import { DataMartsWorkspace } from './DataMartsWorkspace';
import { SessionWorkspace } from './SessionWorkspace';
import { StreamWorkspace } from './StreamWorkspace';
import { OnboardingWorkspace } from './OnboardingWorkspace';
import { EffortBoundedWorkspace } from './EffortBoundedWorkspace';
import { TaskTransitionWorkspace } from './TaskTransitionWorkspace';
import { ShipmentPlansWorkspace } from './ShipmentPlansWorkspace';
import { PersonalDeliveryWorkspace } from './PersonalDeliveryWorkspace';
import { AutomaticCaptureWorkspace } from './AutomaticCaptureWorkspace';

import { PIILifecycleWorkspace } from './PIILifecycleWorkspace';
import { AccessPolicyWorkspace } from './AccessPolicyWorkspace';
import { SupplierSKUConditionsWorkspace } from './SupplierSKUConditionsWorkspace';
import { FinanceMappingWorkspace } from './FinanceMappingWorkspace';
import { BuyerConversationsWorkspace } from './BuyerConversationsWorkspace';
import { SKULaunchWorkspace } from './SKULaunchWorkspace';
import { OrderPaymentsWorkspace } from './OrderPaymentsWorkspace';
import { PayoutReconciliationWorkspace } from './PayoutReconciliationWorkspace';
import { SKUAttributeWorkspace } from './SKUAttributeWorkspace';
import { CoreFieldProvenanceWorkspace } from './CoreFieldProvenanceWorkspace';
import { MonthlyAdoptionWorkspace } from './MonthlyAdoptionWorkspace';
import { ForecastQualityWorkspace } from './ForecastQualityWorkspace';
import { ForecastQualityAutomationWorkspace } from './ForecastQualityAutomationWorkspace';
import { PromptWorkspace } from './PromptWorkspace';
import { QueueHealthWorkspace } from './QueueHealthWorkspace';
import { RFQWorkspace } from './RFQWorkspace';
import { QualityExpiryWorkspace } from './QualityExpiryWorkspace';
import { RequestMetricsWorkspace } from './RequestMetricsWorkspace';
import { RoleDashboardWorkspace } from './RoleDashboardWorkspace';
import { ProcessMapsWorkspace } from './ProcessMapsWorkspace';
import { DashboardHistoryWorkspace } from './DashboardHistoryWorkspace';
import { PackagingPreviewWorkspace } from './PackagingPreviewWorkspace';
import { ImportDefectsWorkspace } from './ImportDefectsWorkspace';
import { SkuMatrixWorkspace } from './SkuMatrixWorkspace';
import { TeamDigestsWorkspace } from './TeamDigestsWorkspace';
import { RetentionWorkspace } from './RetentionWorkspace';
import { AssistantToolsWorkspace } from './AssistantToolsWorkspace';
import { KnowledgeWorkspace } from './KnowledgeWorkspace';
import { AIGatewayWorkspace } from './AIGatewayWorkspace';
import { Catalog } from './Catalog';
import { RuleConfigWorkspace } from './RuleConfigWorkspace';
import { Operations } from './Operations';
import {ReviewsBoundedWorkspace,ContentBoundedWorkspace,IdeasBoundedWorkspace} from './GrowthBoundedWorkspaces';
import { MarketplaceSalesReport } from './MarketplaceSalesReport';
import { FinanceWorkspace } from './FinanceWorkspace';
import { CRMWorkspace } from './CRMWorkspace';
import { DesignerWorkspace } from './DesignerWorkspace';
import { SamplesWorkspace } from './SamplesWorkspace';
import { SupplierDirectoryWorkspace } from './SupplierDirectoryWorkspace';
import { ProcurementWorkspace } from './ProcurementWorkspace';
import { ForecastDecisionsWorkspace } from './ForecastDecisionsWorkspace';
import { LotAllocationsWorkspace } from './LotAllocationsWorkspace';
import { SalesSignalsWorkspace } from './SalesSignalsWorkspace';
import { CatalogQualityWorkspace } from './CatalogQualityWorkspace';
import { ExtendedCatalogExportWorkspace } from './ExtendedCatalogExportWorkspace';
import { SupplyRiskWorkspace } from './SupplyRiskWorkspace';
import { PriceEconomicsWorkspace } from './PriceEconomicsWorkspace';
import { LotCostsWorkspace } from './LotCostsWorkspace';
import { ContentExperimentsWorkspace } from './ContentExperimentsWorkspace';
import { PackagingWorkspace } from './PackagingWorkspace';
import { ContentQualityWorkspace } from './ContentQualityWorkspace';
import { ClaimAttachmentsWorkspace } from './ClaimAttachmentsWorkspace';
import { TimeNormsWorkspace } from './TimeNormsWorkspace';
import { WorkloadWorkspace } from './WorkloadWorkspace';
import { PlanningWorkspace } from './PlanningWorkspace';
import { RadarWorkspace } from './RadarWorkspace';
import { TaskTypesWorkspace } from './TaskTypesWorkspace';
import { ContractsWorkspace } from './ContractsWorkspace';
import { DisposalWorkspace } from './DisposalWorkspace';
import { BusinessCalendarWorkspace } from './BusinessCalendarWorkspace';
import { FoodSpecsWorkspace } from './FoodSpecsWorkspace';
import { QuarantineWorkspace } from './QuarantineWorkspace';
import { NotificationSettingsWorkspace } from './NotificationSettingsWorkspace';
import { PagedTeamWorkspace } from './PagedTeamWorkspace';
import { ProcessUATWorkspace } from './ProcessUATWorkspace';
import { DataWorkspace } from './DataWorkspace';
import { Sprout, Clock, LayoutDashboard, ListTodo, Package, Workflow, Users, Palette, Plug, Wallet, ShieldCheck, Search, Plus, ArrowUpRight, ArrowRight, Check, ChevronRight, Circle, X, Menu, Download, RefreshCw, Leaf, Bell, LogOut } from 'lucide-react';

type Task = {id:string;title:string;role:string;status:string;priority:string;source:string;due_at:string;version:number;assignee_id:string|null;assignee_name:string|null;can_update:boolean;object_ref?:string};
type Audit = {id:string;actor:string;action:string;detail:Record<string,unknown>;created_at:string};
const roleNames:Record<string,string> = {head:'Руководитель',product_manager:'Продакт-менеджер',analyst:'Аналитик',buyer:'Закупщик',logistician:'Логист',designer:'Дизайнер',marketplace_manager:'Менеджер маркетплейсов',finance:'Финансист',admin:'Администратор',viewer:'Наблюдатель'};
import {MarketplaceOperationsWorkspace,initialOperatingContext,type OperatingContext} from './MarketplaceOperationsWorkspace';
// Stylesheets of the retained screens, loaded only with them.
import '../app/approvals-v11.css';
import '../app/contracts.css';
import '../app/disposal.css';
import '../app/food-specs.css';
import '../app/planning.css';
import '../app/quarantine.css';
import '../app/radar.css';
import '../app/samples.css';
import '../app/workload.css';
import {HelpHeading} from '../ui/ContextHelp';
const pages = [{id:'marketplace-sources',name:'Источники маркетплейсов',icon:RefreshCw,permission:'integrations.read'},{id:'marketplace-offers',name:'Сопоставление товаров WB / Ozon',icon:Package,permission:'catalog.read'},{id:'marketplace-stocks',name:'Остатки по складам',icon:Package,permission:'catalog.read'},{id:'management-profit',name:'Управленческая прибыль',icon:Wallet,permission:'finance.read'},{id:'marketplace-sales',name:'Отчёт WB / Ozon',icon:Wallet,permission:'marketplace_reports.read'},{id:'pii-lifecycle',name:'Хранение персональных данных',icon:ShieldCheck,permission:'reviews.read'},{id:'personal-delivery',name:'Личная очередь уведомлений',icon:Bell,permission:'notifications.read'},{id:'automatic-capture',name:'Автоматические отчёты',icon:Clock,permission:'tasks.read'},{id:'access-policies',name:'Политики доступа',icon:ShieldCheck,permission:'team.write'},{id:'shipment-plans',name:'Планы отгрузок и приёмка',icon:Package,permission:'procurement.read'},{id:'supplier-sku-conditions',name:'Условия поставщиков по товарам',icon:Users,permission:'catalog.read'},{id:'finance-mapping',name:'Сопоставление статей',icon:Wallet,permission:'finance.read'},{id:'buyer-conversations',name:'Вопросы и диалоги покупателей',icon:Bell,permission:'reviews.read'},{id:'sku-launch',name:'Запуск товара из идеи',icon:Package,permission:'ideas.read'},{id:'order-payments',name:'Планы оплаты заказов',icon:Wallet,permission:'procurement.read'},{id:'payout-reconciliation',name:'Сверка выплат и поступлений',icon:Wallet,permission:'finance.read'},{id:'overview',name:'Мой день',icon:LayoutDashboard},{id:'tasks',name:'Командная работа',icon:ListTodo},{id:'process-maps',name:'Карты процессов',icon:Workflow,permission:'tasks.read'},{id:'process-uat',name:'Ролевые проверки процессов',icon:ShieldCheck,permission:'tasks.read'},{id:'task-types',name:'Шаблоны задач',icon:ListTodo,permission:'tasks.read'},{id:'catalog',name:'Каталог товаров',icon:Package},{id:'sku-matrix',name:'Матрица товаров · XLSX',icon:Package,permission:'catalog.write'},{id:'import-defects',name:'Дефекты импорта',icon:ShieldCheck,permission:'quality.read'},{id:'approvals',name:'Согласования',icon:ShieldCheck},{id:'notifications',name:'Уведомления',icon:Bell},{id:'team-digests',name:'Дайджесты команды',icon:Clock,permission:'notifications.read'},{id:'notification-settings',name:'Настройки уведомлений',icon:Bell,permission:'notifications.read'},{id:'automation',name:'Автоматизация',icon:Workflow,permission:'automation.write'},{id:'finance',name:'Финансы',icon:Wallet,permission:'finance.read'},{id:'rfqs',name:'Запросы КП',icon:Users,permission:'suppliers.read'},{id:'quality-expiry',name:'Сроки документов',icon:Clock,permission:'compliance.read'},{id:'suppliers',name:'Поставщики',icon:Users,permission:'suppliers.read'},{id:'contracts',name:'Договоры поставщиков',icon:ShieldCheck,permission:'suppliers.read'},{id:'samples',name:'Образцы товаров',icon:Package,permission:'samples.read'},{id:'procurement',name:'Закупки и приёмка',icon:Package,permission:'procurement.read'},{id:'supply-risk',name:'Риск задержки поставки',icon:Clock,permission:'procurement.read'},{id:'disposal',name:'Списание партий',icon:ShieldCheck,permission:'procurement.read'}, {id:'calendar',name:'Рабочий календарь',icon:Clock,permission:'tasks.read'}, {id:'food-specs',name:'Характеристики товара',icon:Package,permission:'catalog.read'},{id:'sku-attributes',name:'Операционные атрибуты товара',icon:Package,permission:'catalog.read'},{id:'core-field-provenance',name:'Источники полей карточки',icon:Package,permission:'catalog.read'}, {id:'quarantine',name:'Карантин партий',icon:ShieldCheck,permission:'procurement.read'},{id:'forecast-decisions',name:'Решения по прогнозам',icon:Package,permission:'procurement.read'},{id:'forecast-quality',name:'Качество прогноза',icon:Clock,permission:'procurement.read'},{id:'forecast-automation',name:'Расписание проверки прогноза',icon:Clock,permission:'procurement.read'},{id:'lot-costs',name:'Себестоимость партий',icon:Wallet,permission:'finance.read'},{id:'lot-allocations',name:'Распределение затрат',icon:Wallet,permission:'finance.read'},{id:'content-experiments',name:'Сравнение карточек',icon:Leaf,permission:'content.read'},{id:'planning',name:'Планирование закупок',icon:Package,permission:'procurement.read'},{id:'price-economics',name:'Экономика цены',icon:Wallet,permission:'finance.read'},{id:'change-reviews',name:'Проверка цен и рекламы',icon:ShieldCheck,permission:'sales.read'},{id:'review-analysis',name:'Темы отзывов',icon:Leaf,permission:'reviews.read'},{id:'data-marts',name:'Аналитические срезы',icon:Wallet,permission:'catalog.read'},{id:'sales-signals',name:'Сигналы продаж',icon:Workflow,permission:'sales.read'},{id:'sales',name:'Продажи',icon:Wallet,permission:'sales.read'},{id:'crm',name:'CRM',icon:Users,permission:'crm.read'},{id:'packaging',name:'Макеты упаковки',icon:Palette,permission:'design.read'},{id:'content-quality',name:'Качество карточек',icon:ShieldCheck,permission:'content.read'},{id:'new-products',name:'Новые продукты · ИИ-упаковка',icon:Palette,permission:'design.read'},{id:'designer',name:'Студия дизайнера',icon:Palette,permission:'design.read'},{id:'reviews',name:'Покупатели',icon:Bell,permission:'reviews.read'},{id:'content',name:'Контент',icon:Leaf,permission:'content.read'},{id:'ideas',name:'Идеи',icon:Leaf,permission:'ideas.read'},{id:'radar',name:'Радар идей',icon:Leaf,permission:'ideas.read'},{id:'compliance',name:'Документы качества',icon:ShieldCheck,permission:'compliance.read'},{id:'quality',name:'Качество данных',icon:ShieldCheck},{id:'catalog-quality',name:'История качества справочника',icon:ShieldCheck,permission:'quality.read'},{id:'catalog-extended-export',name:'Расширенная выгрузка · XLSX',icon:Package,permission:'catalog.read'},{id:'team',name:'Команда',icon:Users},{id:'workload',name:'Нагрузка и сроки',icon:ListTodo,permission:'tasks.read'},{id:'task-transitions',name:'История переходов задач',icon:ListTodo,permission:'tasks.read'},{id:'effort',name:'Замеры трудозатрат',icon:Clock,permission:'tasks.read'},{id:'monthly-adoption',name:'Месячное внедрение',icon:Clock,permission:'tasks.read'},{id:'request-metrics',name:'Проверка подключений',icon:Workflow,permission:'audit.read'},{id:'queue-health',name:'Очередь обработки',icon:Workflow,permission:'audit.read'},{id:'retention',name:'Хранение истории',icon:Clock,permission:'audit.read'},{id:'assistant-tools',name:'Инструменты помощника',icon:Search,permission:'tasks.read'},{id:'knowledge',name:'База знаний',icon:Leaf,permission:'tasks.read'},{id:'ai-gateway',name:'Расходы на ИИ',icon:Wallet,permission:'notifications.read'},{id:'prompts',name:'Промпты и проверки',icon:ShieldCheck,permission:'tasks.read'},{id:'onboarding',name:'Готовность организации',icon:ShieldCheck,permission:'team.read'},{id:'sessions',name:'Активные сессии',icon:ShieldCheck},{id:'streams',name:'Потоки данных',icon:Workflow,permission:'integrations.read'},{id:'integrations',name:'Интеграции',icon:Plug},{id:'audit',name:'Журнал действий',icon:ShieldCheck,permission:'audit.read'}];
const instant = (value:string) => new Date(value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value+'Z');
const date = (value:string) => instant(value).toLocaleDateString('ru-RU',{day:'numeric',month:'short',timeZone:'Europe/Moscow'});
export default function Workspace({initialPage='overview',embeddedUser,onNavigate}:{initialPage?:string;embeddedUser?:User;onNavigate?:(id:string,target?:{kind:'task'|'approval';id:string})=>void}) {
  const [authenticated,setUser]=useState<User|null>(null),[ready,setReady]=useState(false),[demoAvailable,setDemoAvailable]=useState(false);
  const user=embeddedUser??authenticated;
  const [page,setPage]=useState<string>(initialPage),[listRevision,setListRevision]=useState(0),[catalogRevision,setCatalogRevision]=useState(0),[audit,setAudit]=useState<Audit[]>([]);
  const [navQuery,setNavQuery]=useState('');
  const [operatingContext,setOperatingContext]=useState<OperatingContext>(initialOperatingContext);
  const onOperatingPeriod=useCallback((since:string,until:string)=>setOperatingContext(previous=>previous.since===since&&previous.until===until?previous:{...previous,since,until}),[]);
  const [notificationOpen,setNotificationOpen]=useState(0),[teamTarget,setTeamTarget]=useState<{kind:'task'|'approval';id:string}|null>(null);
  const [section,setSection]=useState<string|null>(null),[scenarioKey,setScenarioKey]=useState<string|null>(null);
  const activeSection=workspaceGroups.find(group=>group.id===section);
  const pageTitle=activeSection?.name??(page==='approvals'?'Командная работа':pages.find(p=>p.id===page)?.name);
  const [error,setError]=useState(''),[toast,setInline]=useState(''),[busy,setBusy]=useState(false),[modal,setModal]=useState(false),[mobile,setMobile]=useState(false),[online,setOnline]=useState(true);
  const [clock,setClock]=useState(()=>Date.now());
  useEffect(()=>{if(user)document.getElementById('workspace-main')?.focus({preventScroll:true});},[page,user,section]);
  useEffect(()=>{
    if(!mobile)return;
    const sidebar=document.getElementById('workspace-sidebar'),previous=document.activeElement as HTMLElement|null,overflow=document.body.style.overflow;
    document.body.style.overflow='hidden';sidebar?.querySelector<HTMLElement>('.sidebar-close')?.focus();
    const close=(event:KeyboardEvent)=>{if(event.key==='Escape'){event.preventDefault();setMobile(false);}if(event.key==='Tab'&&sidebar){const fields=Array.from(sidebar.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select:not([disabled]),a[href]'));const first=fields[0],last=fields.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}};
    const resize=()=>{if(window.innerWidth>800)setMobile(false);};resize();window.addEventListener('keydown',close);window.addEventListener('resize',resize);
    return()=>{document.body.style.overflow=overflow;window.removeEventListener('keydown',close);window.removeEventListener('resize',resize);if(previous?.isConnected&&!previous.closest('[inert]'))previous.focus({preventScroll:true});};
  },[mobile]);
  useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),30000);return()=>clearInterval(timer);},[]);
  const [taskRole,setTaskRole]=useState('head'),[assignmentTask,setAssignmentTask]=useState<Task|null>(null);
  const common=useWorkspaceCommonData(user,page,modal);
  const {skus,rules,reset:resetCommon,load:loadCommon}=common;
  const needs=user?pageRequirements(page,user.permissions):[];
  const blocked=needs.filter(resource=>!common.ready(resource));
  const load=useCallback(async(u:User)=>{if(await loadCommon(u))setListRevision(value=>value+1);},[loadCommon]);
  const [install,setInstall]=useState<(Event & {prompt:()=>Promise<void>})|null>(null);
  const can = (permission:string) => !!user?.permissions.includes(permission);
  const realSales=!section&&['sales','marketplace-sales'].includes(page)&&can('marketplace_reports.read');
  useEffect(()=>{if(embeddedUser)return;let active=true;api<{demo:boolean}>('/health').then(h=>{if(active)setDemoAvailable(h.demo);}).catch(()=>{if(active)setError('Не удалось проверить соединение с сервером. Обновите страницу или повторите попытку позже.');}); api<User>('/me').then(async u=>{if(!active)return;setUser(u);}).catch(()=>{}).finally(()=>{if(active)setReady(true);});
    if('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(()=>{});
    const connection=()=>setOnline(navigator.onLine); connection();window.addEventListener('online',connection);window.addEventListener('offline',connection);
    const prompt=(e:Event)=>{e.preventDefault();setInstall(e as Event & {prompt:()=>Promise<void>});}; window.addEventListener('beforeinstallprompt',prompt);
    return()=>{active=false;window.removeEventListener('online',connection);window.removeEventListener('offline',connection);window.removeEventListener('beforeinstallprompt',prompt);};
  },[load,embeddedUser]);
  useEffect(()=>{if(!user||page!=='audit')return;let active=true;api<Audit[]>('/audit').then(value=>{if(active)setAudit(value);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[page,user]);
  useEffect(()=>{if(toast){const id=setTimeout(()=>setInline(''),4500);return()=>clearTimeout(id);}},[toast]);
  // Inside the app shell a retained tool reports through the shared toasts, visible wherever the form was saved.
  const shared=useToastRegion(),region=embeddedUser?shared:null;
  const setToast=useCallback((text:string)=>{if(region&&text)region({text});else setInline(text);},[region]);
  async function action(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn();}catch(e){setError(e instanceof Error?e.message:'Ошибка');}finally{setBusy(false);}}
  async function login(role:string){await action(async()=>{await api('/auth/demo','POST',{role});resetCommon();setModal(false);setAssignmentTask(null);setNotificationOpen(0);setTeamTarget(null);setTaskRole(role);setAudit([]);const u=await api<User>('/me');setUser(u);setOperatingContext(initialOperatingContext());setSection(null);setScenarioKey(null);setPage(initialPage);});}
  function navigate(id:string,scenario?:string){if(embeddedUser&&onNavigate){onNavigate(id);return;}if(id==='notifications'){setNotificationOpen(value=>value+1);return;}setTeamTarget(null);setSection(null);setScenarioKey(scenario??null);setPage(id);setNavQuery('');setMobile(false);window.scrollTo({top:0,left:0,behavior:'instant'});}
  function openSection(id:string,scenario?:string){if(!user||!pages.some(item=>groupForPage(item.id)===id&&navigationAllowed(user,item)))return;setSection(id);setScenarioKey(scenario??null);setPage('overview');setNavQuery('');setMobile(false);window.scrollTo({top:0,left:0,behavior:'instant'});}
  useEffect(()=>{const params=new URLSearchParams(window.location.search);const kind=params.get('workKind'),id=params.get('workId');if(user&&id&&(kind==='task'||kind==='approval')){const timer=setTimeout(()=>{setPage('tasks');setSection(null);setTeamTarget({kind,id});},0);return()=>clearTimeout(timer);}},[user]);
  async function change(t:Task,status:string){await action(async()=>{await api('/tasks/'+t.id,'PATCH',{status,version:t.version});await load(user!);setToast('Статус задачи обновлён');});}
  const today=new Intl.DateTimeFormat('ru-RU',{weekday:'long',day:'numeric',month:'long',timeZone:'Europe/Moscow'}).format(new Date(clock));
  const taskOrigins:Record<string,{page:string;label:string;permission:string}>={marketplace_mapping:{page:'marketplace-offers',label:'Открыть сопоставление товара',permission:'catalog.read'},marketplace_stockout:{page:'marketplace-stocks',label:'Открыть остатки и основание',permission:'catalog.read'},marketplace_sync:{page:'marketplace-sources',label:'Проверить источник данных',permission:'integrations.read'},marketplace_costs:{page:'management-profit',label:'Открыть расходы и прибыль',permission:'finance.read'},marketplace_finance:{page:'management-profit',label:'Проверить финансовые данные',permission:'finance.read'}};
  const taskCard=(t:Task,onTransfer?:()=>void)=><article className="task-card" key={t.id}><div className="task-meta"><span className={'tag '+(t.priority==='high'?'orange':'gray')}>{t.priority==='high'?'Высокий приоритет':'Обычный приоритет'}</span>{t.source!=='manual'&&<Workflow size={15}/>}</div><h3>{t.title}</h3><div className="task-bottom"><span className="avatar small">{roleNames[t.role]?.slice(0,2)}</span><span>{t.assignee_name||roleNames[t.role]}</span><time>{date(t.due_at)}</time></div>{taskOrigins[t.source]&&can(taskOrigins[t.source].permission)&&<button className="fat-button fat-button-secondary secondary" onClick={()=>{const target=taskOrigins[t.source];setOperatingContext(previous=>({...previous,q:t.source==='marketplace_stockout'?(t.object_ref?.split(':')[1]??''):'',account:t.source==='marketplace_stockout'?(t.object_ref?.split(':')[0]??''):t.source==='marketplace_costs'||t.source==='marketplace_finance'?(t.object_ref??''):''}));navigate(target.page);}}>{taskOrigins[t.source].label}</button>}{can('tasks.write')&&t.can_update&&<div className="task-actions">{t.status==='open'&&<button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>change(t,'in_progress')}>Взять в работу <ArrowRight size={13}/></button>}{t.status==='in_progress'&&<><button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>change(t,'waiting')}>Согласовать</button><button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>change(t,'done')}><Check size={13}/> Готово</button></>}{t.status==='waiting'&&can('tasks.approve')&&<><button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>change(t,'done')}><Check size={13}/> Утвердить</button><button className="fat-button fat-button-secondary" disabled={busy} onClick={()=>change(t,'in_progress')}>Вернуть</button></>}</div>}{can('tasks.write')&&can('team.read')&&!['done','cancelled'].includes(t.status)&&(can('team.write')||(t.can_update&&!t.assignee_id))&&<button className="fat-button fat-button-secondary secondary" disabled={busy||!online} onClick={()=>{onTransfer?.();setModal(false);setAssignmentTask(t);}}>Выбрать исполнителя</button>}</article>;
  if(!ready&&!embeddedUser)return <main className="login"><Leaf size={40}/><p>Загружаем рабочее пространство…</p></main>;
  if(!user)return <main className="login"><div className="login-panel"><div className="brand"><span className="brand-icon"><Sprout size={25}/></span>FoodAutoTeam</div><span className="eyebrow">ВАША КОМАНДА. ЕДИНОЕ ПРОСТРАНСТВО.</span><h1>Меньше рутины.<br/>Больше движения.</h1><p>Товары, задачи и процессы — в одном месте. Гибкая платформа, которая растёт вместе с командой.</p>{demoAvailable?<><label>Открыть демо в роли<select id="demo-role" defaultValue="head">{Object.entries(roleNames).map(([r,n])=><option value={r} key={r}>{n}</option>)}</select></label><button className="fat-button fat-button-primary primary" disabled={busy} onClick={()=>login((document.getElementById('demo-role') as HTMLSelectElement).value)}>Открыть рабочее пространство <ArrowRight size={18}/></button><small>Вход по роли · данные WB / Ozon доступны в отчёте</small></>:<><a className="fat-button fat-button-primary primary" href="/api/auth/login">Войти через SSO <ArrowRight size={18}/></a><small>Единый вход через Keycloak. Для первого запуска настройте OIDC на сервере.</small></>}{error&&<div className="error" role="alert">{error}</div>}</div></main>;
  const moduleContent=<>
  {blocked.length>0&&<section className="panel evidence-panel" role="status">{blocked.map(resource=><div key={resource}>{common.error(resource)?<><p className="error" role="alert">Не удалось загрузить {resource==='skus'?'товары':resource==='employees'?'сотрудников':resource==='team'?'нагрузку команды':'правила'}: {common.error(resource)}</p><button className="fat-button fat-button-secondary secondary" onClick={()=>void common.retry(user,resource)}>Повторить загрузку справочника</button></>:<p>Загрузка {resource==='skus'?'товаров':resource==='employees'?'сотрудников':resource==='team'?'нагрузки команды':'правил'}…</p>}</div>)}</section>}
  {blocked.length===0&&!section&&<>
  {page==='notifications'&&<NotificationCenter user={user} onOpenWork={target=>{if(embeddedUser&&onNavigate){onNavigate('tasks',target);return;}navigate('tasks');setTeamTarget(target??null);}}/>}
  {page==='overview'&&<div className="workday-workspace"><RoleDashboardWorkspace user={user} onNavigate={navigate}/><details className="workspace-history"><summary>История и сравнение показателей</summary><DashboardHistoryWorkspace user={user} revision={listRevision} notify={setToast}/></details></div>}
  {page==='process-maps'&&<ProcessMapsWorkspace user={user}/> }
  {page==='process-uat'&&<ProcessUATWorkspace user={user} notify={setToast}/>}
  {page==='sku-matrix'&&<SkuMatrixWorkspace user={user} onChange={()=>load(user)} notify={setToast}/>}
  {page==='import-defects'&&<ImportDefectsWorkspace user={user} onChange={()=>load(user)}/>}
  {page==='team-digests'&&<TeamDigestsWorkspace user={user} onNavigate={navigate}/>}
  {['tasks','approvals'].includes(page)&&<TeamTaskMessenger key={page} user={user} revision={listRevision} initialTarget={teamTarget} initialFilter={page==='approvals'?'approvals':'all'} renderTask={taskCard} notify={setToast} onChange={()=>load(user)}/>}
  {page==='catalog'&&<Catalog user={user} revision={catalogRevision} refresh={()=>load(user)} notify={setToast}/>}
  {page==='automation'&&can('automation.write')&&<><div className="info-strip"><ShieldCheck size={20}/><div><strong>Управляемая автоматизация</strong><p>Правила создают и закрывают внутренние задачи. Настройки сохраняются с проверкой версии и основания. Записи в маркетплейсы отключены.</p></div></div>{rules.map(r=><section className="panel rule-card" key={r.id}><h2>{r.kind==='stock_low'?'Контроль низких остатков':r.kind}</h2><p>Ручная проверка создаёт задачи закупщику при низком остатке и закрывает их после устранения условия.</p><RuleConfigWorkspace user={user} ruleId={r.id} refreshKey={listRevision}/></section>)}<button className="fat-button fat-button-primary primary" disabled={busy||!online} onClick={()=>action(async()=>{const result=await api<{created:number;closed:number}>('/automation/run','POST');await load(user);setToast(`Создано задач: ${result.created}. Закрыто: ${result.closed}.`);})}><Workflow size={16}/> Запустить проверку</button><p className="panel-note">Запуск выше — ручное действие. Расписание выполняет отдельный планировщик только при действующей настройке.</p></>}
  {page==='crm'&&can('crm.read')&&<CRMWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='designer'&&can('design.read')&&<DesignerWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='new-products'&&can('design.read')&&<PackagingAIWorkspace user={user} notify={setToast}/>}
  {page==='suppliers'&&can('suppliers.read')&&<SupplierDirectoryWorkspace user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='samples'&&can('samples.read')&&<SamplesWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='contracts'&&can('suppliers.read')&&<ContractsWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='disposal'&&can('procurement.read')&&<DisposalWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='calendar'&&<BusinessCalendarWorkspace key={user.roles.join(',')} user={user}/>}
  {page==='food-specs'&&can('catalog.read')&&<FoodSpecsWorkspace key={user.roles.join(',')} user={user} notify={setToast}/>}
  {page==='quarantine'&&can('procurement.read')&&<QuarantineWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='notification-settings'&&<NotificationSettingsWorkspace key={user.roles.join(',')} user={user} onRead={()=>load(user)} navigate={navigate}/>}
  {page==='planning'&&can('procurement.read')&&<PlanningWorkspace user={user}/>}
  {page==='radar'&&can('ideas.read')&&<RadarWorkspace key={user.roles.join(',')} user={user} notify={setToast}/>}
  {page==='task-types'&&<TaskTypesWorkspace key={user.roles.join(',')} user={user} notify={setToast} onChange={()=>load(user)}/>}
  {page==='forecast-decisions'&&<div className="analytics-workspace"><ForecastDecisionsWorkspace user={user} notify={setToast}/></div>}
  {page==='lot-costs'&&<div className="analytics-workspace"><LotCostsWorkspace user={user} notify={setToast}/></div>}
  {page==='task-transitions'&&<TaskTransitionWorkspace user={user}/>}
  {page==='effort'&&<div className="analytics-workspace"><EffortBoundedWorkspace user={user} notify={setToast}/></div>}
  {page==='forecast-quality'&&can('procurement.read')&&<ForecastQualityWorkspace user={user} notify={setToast}/>}
  {page==='forecast-automation'&&<ForecastQualityAutomationWorkspace user={user} notify={setToast}/>}
  {page==='monthly-adoption'&&can('tasks.read')&&<MonthlyAdoptionWorkspace user={user} notify={setToast}/>}
  {page==='queue-health'&&<QueueHealthWorkspace user={user} notify={setToast}/>}
      {page==='rfqs'&&<div className="analytics-workspace"><RFQWorkspace user={user} notify={setToast}/></div>}
      {page==='request-metrics'&&<div className="analytics-workspace"><RequestMetricsWorkspace user={user}/></div>}
      {page==='quality-expiry'&&<div className="analytics-workspace"><QualityExpiryWorkspace user={user}/></div>}
      {page==='retention'&&<div className="analytics-workspace"><RetentionWorkspace user={user} notify={setToast}/></div>}
      {page==='assistant-tools'&&<AssistantToolsWorkspace user={user}/>}
      {page==='knowledge'&&<KnowledgeWorkspace user={user}/>}
      {page==='ai-gateway'&&<div className="analytics-workspace"><AIGatewayWorkspace user={user} notify={setToast}/></div>}
  {page==='prompts'&&<div className="analytics-workspace"><PromptWorkspace user={user}/></div>}
  {page==='sessions'&&<div className="analytics-workspace"><SessionWorkspace user={user} notify={setToast}/></div>}
  {page==='streams'&&<div className="analytics-workspace"><StreamWorkspace user={user} notify={setToast} onChange={()=>load(user)}/></div>}
  {page==='onboarding'&&<div className="analytics-workspace"><OnboardingWorkspace user={user} notify={setToast}/></div>}
  {page==='change-reviews'&&<div className="analytics-workspace"><ChangeReviewsWorkspace user={user} notify={setToast}/></div>}
  {page==='review-analysis'&&<div className="analytics-workspace"><ReviewAnalysisWorkspace user={user} skus={skus} notify={setToast}/></div>}
  {page==='data-marts'&&<div className="analytics-workspace"><DataMartsWorkspace user={user}/></div>}
  {page==='lot-allocations'&&<LotAllocationsWorkspace user={user} notify={setToast}/>}
  {page==='sales-signals'&&can('sales.read')&&<SalesSignalsWorkspace user={user} notify={setToast}/>}
  {page==='catalog-quality'&&can('quality.read')&&<CatalogQualityWorkspace user={user} notify={setToast}/>}
  {page==='catalog-extended-export'&&can('catalog.read')&&<ExtendedCatalogExportWorkspace user={user}/>}
  {page==='supply-risk'&&can('procurement.read')&&<SupplyRiskWorkspace user={user} notify={setToast}/>}
  {page==='price-economics'&&can('finance.read')&&<PriceEconomicsWorkspace user={user} notify={setToast}/>}
  {page==='content-experiments'&&<div className="analytics-workspace"><ContentExperimentsWorkspace user={user} notify={setToast}/></div>}
  {page==='packaging'&&<div className="analytics-workspace"><PackagingWorkspace user={user} notify={setToast}/><PackagingPreviewWorkspace user={user} revision={listRevision}/></div>}
  {page==='content-quality'&&<ContentQualityWorkspace user={user} notify={setToast}/>}
  {page==='procurement'&&can('procurement.read')&&<><ProcurementWorkspace user={user} notify={setToast} onChange={()=>load(user)}/><details className="workspace-support-tools"><summary>Претензии по качеству · фото и документы</summary><ClaimAttachmentsWorkspace user={user} revision={listRevision} onChange={()=>load(user)}/></details></>}
  {page==='pii-lifecycle'&&<PIILifecycleWorkspace user={user}/>}
  {page==='personal-delivery'&&<PersonalDeliveryWorkspace user={user} notify={setToast}/>}
  {page==='automatic-capture'&&<AutomaticCaptureWorkspace user={user} notify={setToast}/>}
  {page==='access-policies'&&<AccessPolicyWorkspace user={user} notify={setToast}/>}
  {page==='shipment-plans'&&<ShipmentPlansWorkspace user={user} notify={setToast}/>}
  {page==='supplier-sku-conditions'&&<SupplierSKUConditionsWorkspace user={user} notify={setToast}/>}
  {page==='finance-mapping'&&<FinanceMappingWorkspace user={user} notify={setToast}/>}
  {page==='buyer-conversations'&&<BuyerConversationsWorkspace user={user} notify={setToast}/>}
  {page==='sku-launch'&&<SKULaunchWorkspace user={user} notify={setToast}/>}
  {page==='order-payments'&&<OrderPaymentsWorkspace user={user} notify={setToast}/>}
  {page==='payout-reconciliation'&&<PayoutReconciliationWorkspace user={user} notify={setToast}/>}
  {page==='sku-attributes'&&<SKUAttributeWorkspace user={user} notify={setToast}/>}
  {page==='core-field-provenance'&&<CoreFieldProvenanceWorkspace user={user} notify={setToast}/>}
  {page==='workload'&&<><WorkloadWorkspace user={user}/><TimeNormsWorkspace key={'norms'+user.roles.join(',')} user={user} notify={setToast}/></>}
  {page==='team'&&<PagedTeamWorkspace user={user} revision={listRevision} notify={setToast}/>}

  {page==='reviews'&&<ReviewsBoundedWorkspace user={user} notify={setToast}/> }
  {page==='content'&&<ContentBoundedWorkspace user={user} notify={setToast}/> }
  {page==='ideas'&&<IdeasBoundedWorkspace user={user} notify={setToast}/> }
  {page==='compliance'&&<Operations key={page+user.roles.join()} section={page} user={user} skus={skus} notify={setToast} onChange={()=>load(user)}/>}
  {['integrations','quality','sales'].includes(page)&&!(page==='sales'&&can('marketplace_reports.read'))&&<DataWorkspace key={page+user.roles.join()} section={page} user={user} skus={skus} notify={setToast} onChange={()=>load(user)}/>}
  {['marketplace-sources','marketplace-offers','marketplace-stocks','management-profit'].includes(page)&&<MarketplaceOperationsWorkspace user={user} mode={page==='marketplace-sources'?'sources':page==='marketplace-offers'?'offers':page==='marketplace-stocks'?'stocks':'profit'} context={operatingContext} onContext={setOperatingContext} onNavigate={navigate}/>}
  {['sales','marketplace-sales'].includes(page)&&can('marketplace_reports.read')&&<MarketplaceSalesReport key={JSON.stringify(user)} user={user} initialPeriod={operatingContext} onPeriod={onOperatingPeriod}/>}
  {page==='finance'&&can('finance.read')&&<FinanceWorkspace key={user.roles.join()} user={user} skus={skus} notify={setToast}/>}
  {page==='audit'&&can('audit.read')&&<section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'workspace.4de81844'}}>Последние 100 событий</HelpHeading><span className="tag green">История изменений</span></div><div className="audit-list">{audit.map(a=><div key={a.id}><span className="task-circle"><ShieldCheck size={18}/></span><div><strong>{({'radar.config_saved':'Сохранена политика радара','task.created_from_template':'Создана задача по шаблону','task.checklist_changed':'Обновлён чек-лист задачи','sample.requested':'Запрошен образец','sample.shipped':'Отправлен образец','sample.received':'Получен образец','sample.evaluated':'Оценён образец','sample.accepted':'Образец принят','sample.rejected':'Образец отклонён','crm.customer_created':'Добавлен клиент','crm.customer_updated':'Обновлён клиент','crm.deal_created':'Создана сделка','crm.deal_updated':'Обновлена сделка','crm.deal_stage_changed':'Изменён этап сделки','crm.activity_created':'Добавлен контакт CRM','design.preset_created':'Создан бренд-пресет','design.asset_created':'Загружено фото товара','design.project_created':'Создан макет товара','design.project_updated':'Сохранена версия макета','design.decision':'Принято решение по макету','employee.created':'Добавлен сотрудник','employee.updated':'Обновлён сотрудник','task.assigned':'Назначен исполнитель','task.created':'Создана задача','task.status_changed':'Изменён статус задачи','catalog.stock_changed':'Изменён остаток товара','automation.updated':'Обновлено правило','automation.executed':'Запущена автоматизация','catalog.created':'Создан товар','catalog.updated':'Обновлена карточка товара','catalog.archived':'Товар архивирован','catalog.restored':'Товар возвращён в работу','approval.created':'Создано согласование','approval.decision':'Принято решение','approval.superseded':'Снято устаревшее согласование','approval.route_created':'Создан маршрут','approval.route_updated':'Изменён маршрут','notification.read':'Прочитано уведомление','sla.alerts_created':'Созданы уведомления о просрочке','finance.viewed':'Просмотрены финансы','finance.imported':'Импортирован финансовый отчёт','finance.pnl_viewed':'Просмотрен P&L','finance.reconciled':'Выполнена сверка выплаты','finance.cash_created':'Добавлен плановый платёж','supplier.created':'Создан поставщик','supplier.status_changed':'Изменён этап поставщика','supplier.quote_created':'Добавлено коммерческое предложение','purchase.created':'Создан заказ поставщику','purchase.changed':'Изменён заказ','inventory.issued':'Выполнено складское списание','purchase.received':'Сохранён акт приёмки','idea.created':'Создана идея','idea.decision':'Изменён этап идеи','content.created':'Создан черновик карточки','content.updated':'Обновлена версия карточки','content.approved':'Карточка утверждена внутри команды','review.imported':'Добавлен отзыв','review.draft_saved':'Сохранён черновик ответа','quality.document_added':'Добавлен документ качества','sku.link_suggested':'Предложена связь товара','sku.link_confirmed':'Подтверждена связь товара','sku.policy_updated':'Изменены пороги товара','sku.bundle_updated':'Изменён состав комплекта','data.quality_checked':'Проверено качество справочника','catalog.imported':'Импортирован каталог','integration.registered':'Зарегистрирован кабинет','price.previewed':'Сохранён предпросмотр цены','sales.day_imported':'Обновлены дневные показатели продаж'} as Record<string,string>)[a.action]||a.action}</strong><small>{a.actor} · {date(a.created_at)}</small><code>{JSON.stringify(a.detail)}</code></div></div>)}{!audit.length&&<div className="empty">Действия появятся здесь после изменений</div>}</div></section>}
  </>}
  </>;
  const taskDialogs=<>
  {modal&&<CreateTaskDialog user={user} online={online} initialRole={taskRole} onClose={()=>setModal(false)} onSaved={()=>{setModal(false);void loadCommon(user).then(current=>{if(current){setListRevision(value=>value+1);setToast('Задача создана');}});}}/>}
  {assignmentTask&&<AssignmentDialog user={user} online={online} task={assignmentTask} onClose={()=>setAssignmentTask(null)} onSaved={()=>{setAssignmentTask(null);void loadCommon(user).then(current=>{if(current){setListRevision(value=>value+1);setToast('Исполнитель обновлён');}});}}/>}
  </>;
  if(embeddedUser)return <div className={"fat-legacy-module "+legacyStyles.space} data-ui="retained-tool">{error&&<p className="error" role="alert">{error}</p>}{toast&&<p role="status">{toast}</p>}{moduleContent}{taskDialogs}</div>;
  return <div className="shell"><a className="workspace-skip-link" href="#workspace-main">К содержимому</a><aside id="workspace-sidebar" aria-label="Навигация команды" inert={(modal || assignmentTask!==null) || undefined} className={mobile?'sidebar expanded':'sidebar'}><button className="fat-icon-button sidebar-close" aria-label="Закрыть меню" onClick={()=>setMobile(false)}><X size={20}/></button><div className="brand"><span className="brand-icon"><Sprout size={22}/></span>FoodAutoTeam</div><div className="workspace"><span className="workspace-logo">ST</span><div><strong>Продуктовая команда</strong><small>Рабочее пространство</small></div><ChevronRight size={15}/></div><WorkspaceNavigation user={user} current={page} section={section} onOpenSection={openSection} query={navQuery} onQueryChange={setNavQuery} onNavigate={navigate} pages={pages}/><div className="sidebar-bottom"><div className="growth-card"><div className="growth-icon"><Workflow size={21}/></div><strong>Команда растёт —<br/>платформа готова</strong><p>Добавляйте роли и процессы по мере необходимости.</p><button className="fat-button fat-button-secondary" onClick={()=>navigate('team')}>Открыть роли <ArrowUpRight size={15}/></button></div><div className="profile"><span className="avatar">{roleNames[user.roles[0]].slice(0,2)}</span><div><strong>{roleNames[user.roles[0]]}</strong><small>{user.demo?'Демо-профиль':'Рабочий профиль'}</small></div><button className="fat-button fat-button-secondary" title="Выйти" aria-label="Выйти" onClick={()=>action(async()=>{await api('/auth/logout','POST');resetCommon();setModal(false);setAssignmentTask(null);setUser(null);})}><LogOut size={17}/></button></div></div></aside>{mobile&&<button type="button" className="mobile-navigation-backdrop" aria-label="Закрыть навигацию" onClick={()=>setMobile(false)}/>}
  <div className="main-area" inert={(modal || assignmentTask!==null || mobile) || undefined}><header className="topbar"><button className="fat-icon-button mobile-menu" aria-label="Открыть меню" aria-expanded={mobile} aria-controls="workspace-sidebar" onClick={()=>setMobile(!mobile)}><Menu size={22}/></button><div className="breadcrumb"><span>Рабочее пространство</span><ChevronRight size={14}/><strong>{pageTitle}</strong></div><div className="header-right"><span className={online?'connection':'connection offline'}><i/>{online?'В сети':'Нет сети'}</span>{install&&<button className="fat-button fat-button-secondary" onClick={()=>install.prompt()} title="Установить приложение"><Download size={18}/></button>}<NotificationCenter user={user} openSignal={notificationOpen} onOpenWork={target=>{navigate('tasks');setTeamTarget(target??null);}}/><span className="avatar small">ST</span></div></header>
  <main className="content" id="workspace-main" tabIndex={-1}><div className="demo-banner"><span><Circle size={8} fill="currentColor"/> {realSales?'Данные WB / Ozon из API':user.demo?'Демо-режим':'Рабочий режим'} · {realSales?'Продажи и возвраты ваших кабинетов':user.demo?'Данные для знакомства с платформой':'Данные вашей организации'}</span>{user.demo&&<select aria-label="Демонстрационная роль" value={user.roles[0]} disabled={busy} onChange={e=>login(e.target.value)}>{Object.entries(roleNames).map(([r,n])=><option key={r} value={r}>{n}</option>)}</select>}</div>{error&&<div role="alert" className="error">{error}<button className="fat-icon-button" aria-label="Закрыть ошибку" onClick={()=>setError('')}><X size={16}/></button></div>}
  <div className={section?'page-heading section-heading':page==='overview'?'page-heading workday-heading':'page-heading'}><div><span className="eyebrow">{page==='overview'?today.toUpperCase():'FOODAUTOTEAM / '+pages.find(p=>p.id===page)?.name.toUpperCase()}</span><h1>{section?pageTitle:page==='overview'?'Мой день':pageTitle}</h1><p>{({overview:'Единый ритм команды. От идеи до результата.',tasks:'Задачи, согласования и обсуждения команды в одном пространстве.','process-maps':'Импорт BPMN, история версий и связи шагов с ролями команды.','process-uat':'Ручные сценарии, основания и неизменяемая история проверок своей роли.',catalog:'Единый справочник товаров для всех процессов команды.','import-defects':'Замечания матрицы товаров, ответственные и история решений.','sku-matrix':'Выбор колонок, проверка совпадений и ручное сопоставление строк XLSX.','team-digests':'Расписание внутренних сводок, источники и история расчётов.',approvals:'Решения по ролям, версиям и понятным маршрутам.',notifications:'Просрочки, согласования и важные события для вашей роли.',automation:'Правила, которые превращают отклонения в действия.',crm:'Клиенты, воронка сделок и следующие шаги.',designer:'Создавайте изображения товара и согласовывайте версии.','forecast-automation':'Отдельное расписание фоновой проверки закрытых недель и история внутренних свидетельств.','forecast-quality':'Недельная ошибка сохранённого прогноза, версии порогов и история свидетельств.','forecast-decisions':'Сохранённые расчёты, проверка воспроизводимости и решения закупщика.','lot-allocations':'Документальное распределение расходов между партиями с точным округлением.','lot-costs':'Источники затрат, распределение копеек и фиксация расчёта партии.','price-economics':'Себестоимость, ручные ставки и минимальная маржа перед согласованием цены.','change-reviews':'Версии лимитов и внутреннее согласование предполагаемых изменений.','review-analysis':'Темы, цитаты и черновики идей из отзывов.','data-marts':'Сохраняемые расчёты и отметки свежести источников.','content-experiments':'Ручное сравнение вариантов карточки по наблюдениям команды.',packaging:'Векторные макеты из сведений товара, версии и согласование.','content-quality':'Сверка атрибутов с источниками и наблюдения модерации.',disposal:'Согласование списаний и фиксация фактической операции.',calendar:'Рабочие часы, исключения и расчёт срока задачи.','food-specs':'Фактические данные товара для контента и упаковки.',contracts:'Условия, замечания и внутреннее согласование договора.',quarantine:'Изоляция партий и контроль доступного складского запаса.','notification-settings':'Личные настройки и сводка внутренних уведомлений.',planning:'Прогноз спроса, ручные сценарии и рекомендация пополнения.',radar:'Объяснимое ранжирование идей по настраиваемым весам.','task-types':'Роли, сроки и чек-листы для повторяющихся задач.',samples:'От запроса образца до оценки и решения по чек-листу.',workload:'Нагрузка исполнителей, просрочки и завершения задач.',team:'Роли и нагрузка вашей продуктовой команды.',effort:'Фактическое время и сопоставимая база завершённых задач.','monthly-adoption':'Месячные ответы ролей, фактические замеры и отдельные нормативные оценки.','request-metrics':'Количество запросов и задержки текущего процесса вашей организации.','queue-health':'Контроль доставки событий, повторов и фоновых проходов.',rfqs:'Сохранённое ТЗ, ручная история запросов и контроль ответа.','quality-expiry':'Внутренние маршруты напоминаний по датам документов.',retention:'Предпросмотр и ручная очистка завершённой технической истории.','assistant-tools':'Чтение задач, каталога и регламентов с правами вашей роли.',knowledge:'Версии документов и поиск с правами вашей роли.','ai-gateway':'Локальные настройки протокола, лимиты и учёт резервов.',prompts:'Версии шаблонов и локальные проверки выходных контрактов.',onboarding:'Проверка настроек и подтверждения команды с указанием источников.',sessions:'Управление активными входами в платформу.',streams:'Реестр, контрольные точки и подтверждаемая повторная обработка.',integrations:'Подключайте системы, в которых уже работает команда.',finance:'Отчёты по товарам, сверка выплат и платёжный календарь.',suppliers:'Поставщики, предложения и полная стоимость закупки.',procurement:'Заказ, поставка и приёмка в одном рабочем процессе.','supply-risk':'Сравнение дат поставки, прогноз дефицита и история расчётов.','sales-signals':'Настраиваемые проверки данных продаж и внутренние задачи по отклонениям.',sales:'Цены, реклама и запас по ежедневным данным.',reviews:'Отзывы, черновики ответов и проверка безопасности продукта.',content:'Карточки товаров и внутреннее согласование по версиям.',ideas:'Объяснимый скоринг и решения продуктового комитета.',compliance:'Декларации, сертификаты и контроль сроков.',quality:'Связи товаров, настройки товара и проверка справочника.','catalog-quality':'Ручные снимки полноты связей и дефектов импорта по неделям.','catalog-extended-export':'Выбранные товары, связи, прямые компоненты и пищевые сведения в одном файле.',audit:'История изменений и решений в рабочем пространстве.'} as Record<string,string>)[page]}</p></div><div className="heading-actions">{['catalog','audit'].includes(page)&&<button className="fat-button fat-button-secondary secondary icon-only" aria-label="Обновить данные" disabled={busy} onClick={()=>action(async()=>{await load(user);if(page==='catalog')setCatalogRevision(value=>value+1);if(page==='audit')setAudit(await api<Audit[]>('/audit'));setToast('Данные обновлены');})}><RefreshCw size={17}/></button>}{!section&&['overview','tasks','approvals'].includes(page)&&can('tasks.write')&&<button className="fat-button fat-button-primary primary" disabled={!online||busy} onClick={()=>{setAssignmentTask(null);setTaskRole(user.roles[0]);setModal(true);}}><Plus size={17}/> Создать задачу</button>}</div></div>
  {!['tasks','approvals'].includes(page)&&<WorkflowContext user={user} current={page} pages={pages} onNavigate={navigate} scenarioKey={scenarioKey} onOpenSection={openSection} hidden={!!section}/>}
  {section&&<WorkspaceSectionDirectory key={section+(scenarioKey??'')+JSON.stringify([user.roles,user.permissions])} initialScenario={scenarioKey} section={section} user={user} pages={pages} onNavigate={navigate}/>}
  {moduleContent}
  <footer className="footer"><span>FoodAutoTeam <b>·</b> Пространство для осмысленной работы</span><span>PWA · v0.60</span></footer></main><MobileWorkspaceNavigation user={user} current={page} section={section} menuOpen={mobile} onNavigate={navigate} onMenu={()=>setMobile(!mobile)}/></div>
  {toast&&<div className="toast" role="status"><Check size={18}/>{toast}</div>}
  {taskDialogs}</div>;
}
