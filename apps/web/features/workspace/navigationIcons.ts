import {Activity,Apple,BadgeCheck,Banknote,Bell,BellRing,Blocks,BookOpen,Bot,Boxes,Building,CalendarClock,CalendarDays,CalendarRange,Calculator,ChartColumnBig,ChartLine,ChartPie,CheckCheck,CircleCheckBig,ClipboardCheck,ClipboardList,Clock,Contact,Container,Database,Factory,FileChartColumn,FileUp,FlaskConical,Funnel,Gauge,HandCoins,Handshake,House,Image,Images,KeyRound,Landmark,Layers,LayoutDashboard,LayoutGrid,LayoutList,LayoutTemplate,Lightbulb,Link2,MapPinned,ListChecks,ListTodo,Megaphone,MessageSquareText,MonitorSmartphone,Network,Package,PackageCheck,PackageMinus,PackageOpen,PackagePlus,PackageX,PencilLine,PenTool,Percent,Plug,Receipt,Repeat,Repeat2,Rocket,Route,Scale,ScrollText,Send,Server,Settings,Settings2,Sheet,ShieldCheck,ShoppingBag,Sigma,Signature,SlidersHorizontal,Sparkles,SquareKanban,Stamp,Store,Tag,Tags,Target,Telescope,TestTubes,Truck,Users,UsersRound,Wallet,Warehouse,Workflow,Wrench,Zap,type LucideIcon} from 'lucide-react';

/** Top-level clusters of the sidebar; the order of sections inside each one comes from the navigation registry. */
export const navClusters:{id:string;label:string;spaces:readonly string[]}[]=[
 {id:'work',label:'Работа',spaces:['tasks','chats','products','new-products','content']},
 {id:'money',label:'Продажи и деньги',spaces:['sales','supply','finance']},
 {id:'manage',label:'Управление',spaces:['team','settings']},
];
export const pinnedCluster='Мой день';
export const sectionIcons:Record<string,LucideIcon>={tasks:SquareKanban,chats:MessageSquareText,products:Package,'new-products':Lightbulb,content:Images,sales:ShoppingBag,supply:Warehouse,finance:Wallet,team:Users,settings:Settings};
export const pinnedIcons:Record<string,LucideIcon>={'/':House,'/tasks?scope=mine':CircleCheckBig,'/tasks/calendar':CalendarDays};
/** One icon per child page; a page missing here gets a neutral dot. */
export const pageIcons:Record<string,LucideIcon>={'/chats':MessageSquareText,
 ...pinnedIcons,'/tasks?scope=team':ListTodo,'/tasks/approvals':Stamp,'/tasks/recurring':Repeat,'/tasks/templates':LayoutTemplate,'/team/rules':ListChecks,'/operations':Activity,'/operations/autopilot':Bot,
 '/products':LayoutList,'/products/fill':PencilLine,'/products/import':FileUp,'/products/quality':Link2,'/products/specs':Apple,'/products/attributes':Tags,'/products/readiness':BadgeCheck,'/products/documents':ShieldCheck,
 '/products/discovery':Telescope,'/products/ideas':Sparkles,'/products/new':Rocket,'/products/development':FlaskConical,'/products/samples':TestTubes,
 '/products/content':LayoutGrid,'/products/editor':Image,'/products/design':PackageOpen,'/products/designer':PenTool,
 '/sales/actions':ClipboardCheck,'/sales/b2b/orders':ScrollText,'/sales':LayoutDashboard,'/sales/focus':Target,'/sales/month':CalendarRange,'/sales/signals':BellRing,'/sales/report':FileChartColumn,'/sales/trends':ChartLine,'/sales/channels':Store,'/sales/abc':ChartColumnBig,'/sales/geo':MapPinned,'/sales/funnel':Funnel,'/sales/prices':Tag,'/sales/ads':Megaphone,'/sales/reviews':MessageSquareText,'/sales/clients':Handshake,'/sales/b2b':Building,
 '/supply/issues':PackageMinus,'/supply':PackagePlus,'/supply/ozon':Route,'/supply/turnover':Repeat2,'/supply/parameters':SlidersHorizontal,'/supply/orders':ClipboardList,'/supply/shipments':Truck,'/supply/stock':Boxes,'/supply/warehouse':Container,'/supply/wb':PackageCheck,'/supply/stuck':PackageX,'/supply/lots':CalendarClock,'/supply/suppliers':Factory,'/supply/sourcing':Network,'/supply/rfq':Send,'/supply/contracts':Signature,
 '/finance':ChartPie,'/finance/pnl':Sheet,'/finance/unit':Calculator,'/finance/ozon-fees':Percent,'/finance/wb':Landmark,'/finance/payouts':Banknote,'/finance/payouts/register':CheckCheck,'/finance/supplier-payments':HandCoins,'/finance/expenses':Receipt,'/finance/requests':ClipboardCheck,'/finance/calendar':CalendarRange,'/products/costs':Scale,'/finance/lot-costs':Layers,'/finance/calculations':Sigma,
 '/team':UsersRound,'/team/people':Contact,'/team/workload':Gauge,'/team/time':Clock,'/team/processes':Workflow,'/team/knowledge':BookOpen,
 '/settings/notifications/telegram':Send,'/settings':Settings2,'/settings/integrations':Plug,'/settings/onec':Database,'/settings/launch':Rocket,'/settings/access':KeyRound,'/settings/modules':Blocks,'/settings/notifications':Bell,'/settings/calendar':CalendarClock,'/settings/automation':Zap,'/settings/system':Server,'/settings/audit':ScrollText,'/settings/sessions':MonitorSmartphone,'/settings/tools':Wrench,
};
export const pageIcon=(href:string):LucideIcon|undefined=>pageIcons[href]??pageIcons[href.split('?')[0]];
