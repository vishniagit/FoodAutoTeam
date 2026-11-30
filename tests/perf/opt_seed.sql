-- Applied only by the private-socket harness. day0 is the latest observed day.
INSERT INTO local_accounts (id, tenant_id, created_at, updated_at, login, roles, password_hash, active, version)
VALUES ('opt-head', 'opt', :'day0', :'day0', 'opt-head', '["head"]', 'synthetic', true, 1);
INSERT INTO oidc_sessions (token_hash, public_id, expires_at, roles, subject, tenant_id)
VALUES (encode(sha256(convert_to('opt-local-perf', 'UTF8')), 'hex'), 'opt-perf', '2099-01-01', '["head"]', 'local:opt-head', 'opt');

CREATE TEMP TABLE opt_providers (n int, provider text);
INSERT INTO opt_providers VALUES (0, 'wb'), (1, 'ozon'), (2, 'ym');

INSERT INTO skus (id, tenant_id, created_at, updated_at, code, name, category, stock, price, cost, channels, brand, status)
SELECT 'opt-sku-' || i, 'opt', :'day0', :'day0', 'SKU-' || lpad(i::text, 3, '0'), 'Товар ' || lpad(i::text, 3, '0'),
       'Категория ' || (i % 12), i % 37, 200 + i, 90 + i, '["wb","ozon","ym"]', 'Учебная марка',
       CASE WHEN i <= 136 THEN 'active' WHEN i <= 151 THEN 'paused' ELSE 'archived' END
FROM generate_series(1, 161) i;

INSERT INTO marketplace_accounts (id, tenant_id, created_at, updated_at, provider, account_key, label, secret_ref)
SELECT provider, 'opt', :'day0', :'day0', provider, 'OPT', provider || ' OPT', 'unused' FROM opt_providers;
INSERT INTO marketplace_offers (id, tenant_id, created_at, updated_at, account_id, external_sku, product_id, article, name, barcodes, sku_id, unit_factor, packaging, confirmed_by, version)
SELECT provider || '-' || i, 'opt', :'day0', :'day0', provider, (10000+i)::text, (10000+i)::text, 'SKU-' || lpad(i::text, 3, '0'),
       'Товар ' || lpad(i::text, 3, '0'), '[]', 'opt-sku-' || i, 1, 'unit', 'local:opt-head', 1
FROM opt_providers CROSS JOIN generate_series(1, 161) i;

INSERT INTO marketplace_sync_jobs (id, tenant_id, created_at, updated_at, account_id, stream_id, kind, since, until, status, checkpoint, pages, attempts, next_attempt_at, result)
SELECT provider || '-' || kind, 'opt', :'day0', :'day0', provider, provider || '-' || kind, kind,
       :'day0'::date - 139, :'day0', 'done', '{}', 1, 1, :'day0', '{}'
FROM opt_providers CROSS JOIN unnest(ARRAY['finance','sales','orders','stocks','reviews']) AS kinds(kind);

CREATE TEMP TABLE opt_rows AS
SELECT i, kind, p.provider, 1 + ((i-1)/3 % 161) AS sku, :'day0'::date - ((i-1)/483 % 140) AS day
FROM (VALUES ('finance', 174000), ('sales', 46000), ('orders', 42000), ('prices', 483), ('reviews', 2500)) k(kind, count)
CROSS JOIN LATERAL generate_series(1, count) i JOIN opt_providers p ON p.n = (i-1)%3;

INSERT INTO marketplace_facts (id, tenant_id, created_at, updated_at, account_id, kind, source_id, external_sku, day, category, amount, quantity, raw, payload_hash, revision, job_id)
SELECT kind || '-' || i, 'opt', day, day, provider, kind, kind || '-' || i, (10000+sku)::text, day,
       CASE kind WHEN 'sales' THEN CASE WHEN i % 43 = 0 THEN 'return' ELSE 'sale' END
                 WHEN 'orders' THEN 'order' WHEN 'finance' THEN 'revenue' ELSE kind END,
       200 + sku, 1 + i%11,
       CASE kind WHEN 'reviews' THEN json_build_object('text', (ARRAY['Вкусно', 'Сломана упаковка', 'Цена высокая'])[i%3+1],
               'rating', i%5+1, 'createdDate', day::text || 'T10:00:00Z', 'state', 'none')
                 WHEN 'prices' THEN json_build_object('price', json_build_object('price', 200+sku, 'value', 200+sku),
                         'sizes', json_build_array(json_build_object('price', 200+sku)), 'discount', 0)
                 ELSE json_build_object('date', day, 'price', 200+sku) END,
       md5(kind || i), 1, provider || '-' || kind
FROM opt_rows;

INSERT INTO marketplace_facts (id, tenant_id, created_at, updated_at, account_id, kind, source_id, external_sku,
                               day, category, quantity, raw, payload_hash, revision, job_id)
SELECT 'stock-' || offer.id, 'opt', :'day0', :'day0', offer.account_id, 'stocks', offer.id, offer.external_sku,
       :'day0', 'quantity', 40, '{"cluster_name":"Учебный регион"}', md5(offer.id), 1, offer.account_id || '-stocks'
FROM marketplace_offers offer WHERE offer.tenant_id = 'opt';

INSERT INTO reviews (id, tenant_id, created_at, updated_at, source_id, channel, sku_id, text, rating, status, safety_flag, draft, version)
SELECT 'review-' || i, 'opt', stamp, stamp, 'old-' || i, (ARRAY['WB', 'Ozon', 'ЯМ'])[p.n+1], 'opt-sku-' || (i%161+1),
       (ARRAY['Вкусно', 'Сломана упаковка', 'Цена высокая'])[i%3+1],
       i%5+1, CASE WHEN i%4=0 THEN 'new' ELSE 'answered' END, false, '', 1
FROM generate_series(1, 2500) i JOIN opt_providers p ON p.n=i%3
CROSS JOIN LATERAL (SELECT :'day0'::date - (i%140) + make_interval(mins => i%1440) AS stamp) t;

INSERT INTO fact_sku_day (id, tenant_id, created_at, updated_at, day, provider, account_id, sku_id, offer, grain, complete_mask, completeness, source,
                         seller_units, seller_amount, units, revenue, revenue_operational, returns, returns_amount, orders, orders_units)
SELECT 'fact-day-' || i, 'opt', day, day, day, p.provider, p.provider, 'opt-sku-' || sku, (10000+sku)::text, 'offer', 32767, '{}', '{}',
       units, units*(200+sku), units, units*(200+sku), units*(200+sku), 0, 0, units+1, units+1
FROM generate_series(0, 13999) i JOIN opt_providers p ON p.n = i%3
CROSS JOIN LATERAL (SELECT 1 + i/3%80 AS sku, :'day0'::date - i/240 AS day,
       3+i/240%5+CASE WHEN i<8 THEN 60 ELSE 0 END AS units) t;

INSERT INTO marketplace_stock_days (id, tenant_id, created_at, updated_at, account_id, provider, offer_key, sku_id, day, stock_end, in_stock)
SELECT 'stock-day-' || i, 'opt', day, day, p.provider, p.provider, (10000+sku)::text, 'opt-sku-' || sku, day,
       CASE WHEN i%13=0 THEN 0 ELSE 15+i%17 END, i%13<>0
FROM generate_series(0, 5999) i JOIN opt_providers p ON p.n = i%3
CROSS JOIN LATERAL (SELECT 1 + i/3%60 AS sku, :'day0'::date - i/180 AS day) t;
INSERT INTO marketplace_snapshots (id, tenant_id, created_at, updated_at, account_id, job_id, kind, captured_at, payload)
SELECT 'stocks-' || provider, 'opt', :'day0', :'day0', provider, provider || '-stocks', 'stocks', :'day0', '{"rows": []}'
FROM opt_providers;

INSERT INTO calculation_records (id, tenant_id, created_at, updated_at, sku_id, kind, request_key, request_hash, fingerprint, snapshot, created_by)
SELECT 'calc-' || i, 'opt', ts, ts, 'opt-sku-' || (i%161+1), 'forecast', i::text, md5(i::text), md5(i::text), '{}', 'local:opt-head'
FROM generate_series(1, 217000) i CROSS JOIN LATERAL (SELECT :'day0'::date - (217000-i)*interval '55 seconds' AS ts) t;

INSERT INTO worker_cycles (id, tenant_id, created_at, updated_at, started_at, finished_at, status, error_code, summary)
SELECT 'cycle-' || i, 'opt', ts, ts, ts, ts+interval '2 seconds', CASE WHEN i%100=0 THEN 'failed' ELSE 'succeeded' END,
       CASE WHEN i%100=0 THEN 'synthetic' ELSE '' END, json_build_object('stage', 'stocks', 'processed', i%100)
FROM generate_series(1, 239000) i CROSS JOIN LATERAL (SELECT :'day0'::date - (239000-i)*interval '50 seconds' AS ts) t;

INSERT INTO audit (id, tenant_id, created_at, updated_at, actor, action, detail)
SELECT 'audit-' || i, 'opt', ts, ts, 'local:opt-head',
       (ARRAY['sku.update','task.created','offer.updated','auth.login','marketplace.sync','worker.cycle'])[i%6+1],
       json_build_object('id', 'opt-sku-' || (i%161+1), 'status', 'synthetic')
FROM generate_series(1, 114000) i CROSS JOIN LATERAL (SELECT :'day0'::date - (114000-i)*interval '105 seconds' AS ts) t;

-- The payload bytes are configurable so latency runs can keep tmpfs usage low.
-- Repeating 32-byte hash blocks across pages keeps the volume deterministic,
-- with noncompressible bytes within a page to exercise TOAST storage.
CREATE TEMP TABLE opt_page_payloads AS
SELECT p, left(string_agg(md5(p || ':' || n), '' ORDER BY n), :page_bytes) AS payload
FROM generate_series(0, 31) p CROSS JOIN generate_series(1, (:page_bytes+31)/32) n GROUP BY p;
INSERT INTO marketplace_sync_pages (id, tenant_id, created_at, updated_at, job_id, number, request_cursor, next_cursor, payload, payload_hash)
SELECT 'page-' || i, 'opt', ts, ts, p.provider || '-finance', i, '{}', '{}',
       json_build_array(json_build_object('data', payload)), md5(pages.payload)
FROM generate_series(1, 88000) i JOIN opt_providers p ON p.n=i%3 JOIN opt_page_payloads pages ON pages.p=i%32
CROSS JOIN LATERAL (SELECT :'day0'::date - (88000-i)*interval '136 seconds' AS ts) t;
ANALYZE;
