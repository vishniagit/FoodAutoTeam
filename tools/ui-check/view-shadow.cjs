// Local responses for view preferences. No table rows, columns or API writes.
function shadowView(method, pathname, body) {
  const match = pathname.match(/^\/api\/v3\/tables\/([^/]+)\/views(?:\/([^/]+))?$/);
  if (!match || !body || typeof body !== 'object' || Array.isArray(body)) return undefined;
  if (!((method === 'PATCH' && match[2]) || (method === 'POST' && !match[2]))) return undefined;
  const table_id = decodeURIComponent(match[1]);
  return {...body, table_id, id: match[2] ? decodeURIComponent(match[2]) : `visual-view:${table_id}`,
    version: (Number.isInteger(body.version) ? body.version : 0) + 1};
}
module.exports = {shadowView};
