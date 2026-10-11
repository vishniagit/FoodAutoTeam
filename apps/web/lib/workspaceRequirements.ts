export type WorkspaceResource='skus'|'employees'|'team'|'rules'|'notificationPresence';
const skuPages=new Set(['review-analysis','finance','compliance','quality','sales']);
export function pageRequirements(page:string,permissions:string[]):WorkspaceResource[]{
 const needs:WorkspaceResource[]=[];
 if(skuPages.has(page)&&!(page==='sales'&&permissions.includes('marketplace_reports.read'))&&permissions.includes('catalog.read'))needs.push('skus');
 if(page==='automation'&&permissions.includes('automation.write'))needs.push('rules');
 return needs;
}
export function workspaceRequirements(page:string,_modal:boolean,permissions:string[]):WorkspaceResource[]{
 const needs=pageRequirements(page,permissions);
 if(permissions.includes('notifications.read'))needs.push('notificationPresence');
 return needs;
}
