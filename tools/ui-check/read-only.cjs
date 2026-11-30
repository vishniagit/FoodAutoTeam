const readOnlyPosts = new Set([
  '/api/v3/reports/query', '/api/v3/reports/query-batch', '/api/v3/reports/chart-guidance',
  '/api/v3/explain', '/api/v3/new-products/unit-calculator',
]);

function isReadOnlyPost(pathname) {
  return readOnlyPosts.has(pathname) || /^\/api\/v3\/autopilot\/rules\/[^/]+\/trial$/.test(pathname);
}

module.exports = { isReadOnlyPost };
