import {routes} from '../lib/nav';
/** Static pages owned by Codex. Product entity tabs are maintained by Claude. */
export const codexPageRoutes=routes.filter(route=>route.href==='/'||route.href==='/chats'||route.href.startsWith('/products')||route.href.startsWith('/tasks')||route.href.startsWith('/operations')||['/settings/calendar','/settings/tools','/sales/b2b'].includes(route.href));
export const redirectPageRoutes=routes.filter(route=>route.redirectTo);
/** Renamed pages must also render their canonical source H1 without a shell override. */
export const renamedPageRoutes=routes.filter(route=>['/sales/report','/sales/channels','/supply','/supply/shipments','/supply/ozon','/finance/supplier-payments','/sales/reviews','/sales/reviews/questions','/sales/reviews/drafts','/sales/reviews/templates','/sales/reviews/insights'].includes(route.href));
export const claudePageRoutes=routes.filter(route=>!codexPageRoutes.includes(route)&&!redirectPageRoutes.includes(route));
