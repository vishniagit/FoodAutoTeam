// Local responses for view preferences. No table rows, columns or API writes.
const temporaryViewId = tableId => `visual-view:${tableId}`;

function shadowView(method, pathname, body) {
  const match = pathname.match(/^\/api\/v3\/tables\/([^/]+)\/views(?:\/([^/]+))?$/);
  if (!match || !body || typeof body !== 'object' || Array.isArray(body)) return undefined;
  if (!((method === 'PATCH' && match[2]) || (method === 'POST' && !match[2]))) return undefined;
  const table_id = decodeURIComponent(match[1]);
  return {...body, table_id, id: match[2] ? decodeURIComponent(match[2]) : temporaryViewId(table_id),
    version: (Number.isInteger(body.version) ? body.version : 0) + 1};
}

function explainUsingShadowView(body) {
  const filters = body?.filters;
  if (body?.source !== 'ai_table' || typeof filters?.table_id !== 'string' ||
      filters.view_id !== temporaryViewId(filters.table_id)) return undefined;
  const {view_id, ...viewFilters} = filters;
  return {...body, filters:viewFilters};
}

module.exports = {shadowView, explainUsingShadowView};
