import {routes} from '../lib/nav';
/** Static pages owned by Codex. Product entity tabs are maintained by Claude. */
export const codexPageRoutes=routes.filter(route=>route.href==='/'||route.href.startsWith('/products')||route.href.startsWith('/tasks')||route.href.startsWith('/operations')||['/settings/calendar','/settings/tools','/sales/b2b'].includes(route.href));
export const redirectPageRoutes=routes.filter(route=>route.redirectTo);
export const claudePageRoutes=routes.filter(route=>!codexPageRoutes.includes(route)&&!redirectPageRoutes.includes(route));
