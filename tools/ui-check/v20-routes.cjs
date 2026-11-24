const fs = require('node:fs');
const path = require('node:path');

const source = file => fs.readFileSync(path.join(__dirname, '../../apps/platform/src', file), 'utf8');
const matchingKeys = (text, pattern) => [...text.matchAll(pattern)].map(match => match[1]);
const presetted = (route, key, values) => values.map(value => route + '&' + key + '=' + encodeURIComponent(value));

async function auditRoutes(routes, read, me) {
  const permissions = new Set(me.permissions);
  const has = permission => permissions.has(permission);
  const out = [];
  for (const route of routes) {
    const url = new URL(route, 'http://localhost');
    const tab = url.searchParams.get('tab');
    if (url.pathname === '/new-products' && tab !== 'committee' && !has('ideas.read')) continue;
    if (url.pathname === '/new-products' && tab === 'committee' && !has('committee.read')) continue;
    if (url.pathname === '/supply' && !has('procurement.read')) {
      if (['orders','lots','shipments','parameters','risks','quarantine','issues'].includes(tab)) continue;
      if (tab === 'fulfillment' && !has('finance.read')) continue;
      if (tab === 'conditions' && !(has('catalog.read') && has('suppliers.read'))) continue;
    }
    // The sweep opens the permitted Settings tabs from the profile.
    if (url.pathname === '/settings' && tab !== 'profile') continue;
    if (url.pathname === '/reports' && tab === 'marketplaces') {
      if (!has('marketplace_reports.read')) continue;
      const views = matchingKeys(source('sections/reports/MarketplaceAnalytics.tsx').split('const viewSpecs = ')[1].split('] as const;')[0], /\["([a-z]+)",/g);
      for (const provider of ['wb', 'ozon']) {
        out.push(...presetted(route + '&provider=' + provider, 'view', views.filter(view =>
          (view !== 'scenarios' || provider === 'ozon') && (view !== 'reconciliation' || has('integrations.read')))));
      }
      continue;
    }
    if (url.pathname === '/sales' && tab === 'elasticity' && !has('finance.read')) continue;
    if (url.pathname === '/editor' && tab === 'packaging' && !has('design.read')) continue;
    out.push(route);
    if (url.pathname === '/finance' && tab === 'expenses') {
      const expenseTabs = source('sections/finance/x7-copy.ts').split('tabs: {')[1].split('},')[0];
      out.push(...presetted(route, 'expenseTab', matchingKeys(expenseTabs, /^\s*(\w+):/gm).filter(key => key !== 'journal')));
    }
    if (url.pathname === '/sales' && ['trends', 'marketplaces'].includes(tab)) {
      out.push(...presetted(route, 'provider', ['wb', 'ozon']));
    }
    if (url.pathname === '/sales' && tab === 'prices') {
      out.push(...presetted(route, 'priceTab', ['own', 'competition', 'promos', 'floors',
        ...(has('price_economics.read') ? ['economics'] : [])]));
      out.push(...presetted(route + '&priceTab=promos', 'provider', ['wb', 'ozon']),
        route + '&priceTab=floors&period=30d');
    }
    if (url.pathname === '/sales' && tab === 'ads' && has('sales.read')) {
      out.push(...presetted(route, 'marketing', ['calendar', 'campaigns', 'creators', 'expenses', 'links', 'placements']));
      out.push(...presetted(route + '&marketing=campaigns', 'provider', ['wb', 'ozon']),
        route + '&marketing=campaigns&provider=wb&period=30d');
    }
    if (url.pathname === '/supply' && tab === 'marketplace') {
      out.push(...['wb', 'ozon', 'ym'].flatMap(provider => presetted(
        route + '&provider=' + provider, 'group', ['products', 'regions', 'warehouses'])));
    }
    if (url.pathname === '/reports' && tab === 'builder') {
      out.push(...presetted(route, 'template', matchingKeys(source('sections/reports/starters.ts'), /\bid: "([^"]+)"/g)));
    }
    if (url.pathname === '/feedback' && tab === 'feed') out.push(route + '&kind=question');
    if (url.pathname === '/tasks' && tab === 'list') {
      const views = source('sections/tasks/copy.ts').split('views: {')[1].split('},')[0];
      out.push(...presetted(route, 'view', matchingKeys(views, /^\s*(\w+):/gm)));
    }
  }
  if (routes.some(route => route.startsWith('/products?'))) {
    const id = (await read('/api/v3/products?limit=1'))?.items?.[0]?.id;
    if (id) out.push(...['overview', 'pulse', 'sales', 'stocks', 'data', 'content', 'economics', 'quality', 'history', ...(has('design.read') ? ['media'] : [])]
      .map(tab => '/products/' + encodeURIComponent(id) + '?tab=' + tab));
  }
  if (routes.some(route => route.startsWith('/tables?'))) {
    const items = (await read('/api/v3/tables'))?.items ?? [];
    const examples = [items.find(item => item.source_kind !== 'system'), items.find(item => item.source_kind === 'system')].filter(Boolean);
    out.push(...examples.map(item => '/tables/' + encodeURIComponent(item.id)));
  }
  if (routes.some(route => route.startsWith('/tasks?'))) {
    const task = (await read('/api/v3/tasks?limit=1'))?.items?.[0];
    if (task) out.push('/tasks?tab=list&task=' + encodeURIComponent(task.id), '/tasks/' + encodeURIComponent(task.id));
  }
  if (has('autopilot.read') && routes.includes('/autopilot?tab=queue')) {
    const draft = (await read('/api/v3/autopilot/decisions?status=draft&limit=1'))?.items?.[0];
    if (draft) out.push('/autopilot?tab=queue&action=' + encodeURIComponent(draft.id));
  }
  if (has('mp_actions.read') && routes.includes('/factory?tab=queue')) {
    const draft = (await read('/api/v3/actions?status=draft&limit=1'))?.items?.[0];
    if (draft) out.push('/factory?tab=queue&action=' + encodeURIComponent(draft.id));
  }
  if (routes.some(route => route.startsWith('/reports?'))) {
    const report = (await read('/api/v3/reports'))?.items?.[0];
    const dashboard = (await read('/api/v3/dashboards'))?.items?.[0];
    if (report) out.push('/reports/' + encodeURIComponent(report.id));
    if (dashboard) out.push('/reports?tab=dashboards&dashboard=' + encodeURIComponent(dashboard.id));
  }
  if (routes.some(route => route.startsWith('/editor?'))) {
    const project = (await read('/api/v3/editor/projects?limit=1'))?.items?.[0];
    const sku = (await read('/api/v3/editor/products?limit=1'))?.items?.[0]?.id;
    out.push('/editor?mode=layout', '/editor?mode=photo', '/editor?mode=layout&view=projects');
    if (sku) out.push(...['photo', 'images'].map(mode => '/editor?mode=' + mode + '&sku=' + encodeURIComponent(sku)));
    if (project) out.push('/editor?mode=layout&project=' + encodeURIComponent(project.id));
  }
  return [...new Set(out)];
}

module.exports = { auditRoutes };
