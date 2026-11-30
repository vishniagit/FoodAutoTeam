import { TagAssignment } from "../settings/ProductTags";
import ProductPulse from "./ProductPulse";
import { ProductAudit } from "./CardAudit";
import { auditCopy } from "./audit-model";
import { LossValue, lossHint, lossRequest } from "./LostRevenue";
import { ms1 } from "../../i18n/ms1";
import { EconomicsRates } from "../sales/EconomicsRates";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { ExplainValue } from "../../explain/ExplainValue";
import { type ExplainRequest } from "../../explain/model";
import { kpiAttention } from "../../explain/screen";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { CustomFields } from "../../ui/CustomFields";
import PriceAdvice from "../ai/PriceAdvice";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { useRouter } from "@tanstack/react-router";
import { layoutCopy as l1 } from "../../i18n/layout";
import { TableRows } from "../../ui/TableRows";
import { useScreenState, useScreenParams } from "../../experience/Navigation";
import RevenueBasis from "../../ui/RevenueBasis";
import { f as factoryCopy } from "../factory/copy";
import { Suspense } from "react";
import { m as marketingCopy } from "../marketing/copy";
import { marketingKey } from "../marketing/shared";
import type { Guidance } from "../../ui/use-chart-guidance";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { getMe, result, sessionKey } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  PageHeader,
  EmptyState,
  Badge,
  Button,
  Card,
  Kpi,
  MarketplaceTag,
  Skeleton,
} from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { date } from "../../lib/format";
import { StatusActions, StatusBadge, StatusHistory,
  PauseBanner,
} from "./ProductStatus";
import { useStatusReasons } from "./status-api";
import { p } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import { number, providerName } from "./model";
import { Photo, Value } from "./shared";
import "./products.css";
import { CatalogData } from "./CatalogData";
import { CatalogDocuments } from "./CatalogDocuments";
import ProductPhotos from "../editor/ProductPhotos";
import { photoCopy } from "../editor/photo-copy";
import { imagesCopy, imagesHref } from "../editor/images-copy";
import { c } from "./catalog-copy";
import { useObjectFileDrop } from "../../ui/DragDrop";
import { PriceFloors, priceRules } from "../sales/PriceRules";
const Chart = lazy(() => import("../../ui/LiveChart"));
type Detail = components["schemas"]["ProductDetail"];
type Point = components["schemas"]["SeriesPoint"];

export default function ProductScreen({ id }: { id: string }) {
  const router = useRouter({ warn: false });
  const files = useObjectFileDrop("product", id);
  const params = useScreenParams();
  const [tab, setTab] = useScreenState(
    `product:${id}:tab`,
    (params) => params.get("tab") || "overview",
  );
  const period = params.get("period") ?? undefined;
  const provider = (
    ["all", "wb", "ozon", "ym"].includes(params.get("provider") ?? "")
      ? params.get("provider")
      : "all"
  ) as "all" | "wb" | "ozon" | "ym";
  const me = useQuery({
    queryKey: sessionKey,
    queryFn: getMe,
    staleTime: 60_000,
  });
  const query = useQuery({
    queryKey: [
      "platform",
      "products",
      "detail",
      id,
      period,
      provider,
      me.data?.id,
    ],
    enabled: !!me.data,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/products/{sku}", {
          params: { path: { sku: id }, query: { period, provider } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const history = useQuery({
    queryKey: ["platform", "products", "timeline", id],
    enabled: !!me.data && tab === "history",
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/products/{sku}/timeline", {
          params: { path: { sku: id } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const d = query.data;
  const finance = me.data?.permissions.includes("finance.read");
  const salesPeriod = d?.sales_period;
  const markers = useQuery({
    queryKey: [...marketingKey, "markers", id, salesPeriod],
    enabled: tab === "sales" && !!salesPeriod && !!me.data?.permissions.includes("marketing.read"),
    queryFn: () => result(api.GET("/v3/marketing/markers", {
      params: { query: { sku_id: id, since: salesPeriod!.since, until: salesPeriod!.until } },
    })),
  });
  const clickDays = new Map(markers.data?.days?.map(row => [row.day, row.clicks]));
  const annotations = markers.data?.items?.map(row => ({
    day: row.day, label: `${row.title} · ${marketingCopy.clicks} ${clickDays.get(row.day) ?? 0}`,
  }));
  const explain = (metric: string): ExplainRequest | undefined => d && ({
    source: "products", metric, period: d.product_period ?? d.sales_period, filters: { sku: id },
  });
  return (
    <ScreenLayout
      page={`products:${tab}:${id}`}
      className="stack dashboard-gap p4-detail"
      {...files.handlers}
    >
      {files.state}
      <QueryState query={query} />
      {d && (
        <>
          <div className="product-page-heading">
            <PageHeader
              title={d.product.name}
              subtitle=""
              truncateTitle
              action={
                <Button
                  variant="ghost"
                  onClick={() => {
                    const trail = (
                      router?.history.location.state as
                        { p23Trail?: unknown[] } | undefined
                    )?.p23Trail;
                    if (trail?.length && router.history.canGoBack())
                      router.history.back();
                    else router?.history.push("/products");
                  }}
                >
                  {l1.backToProducts}
                </Button>
              }
            />
            <div className="product-summary">
              <Photo key={id} product={d.product} />
              <div className="product-summary-identity">
                <strong>{d.product.code}</strong>
                <div className="inline">
                  {d.product.marketplaces.map((market) => (
                    <MarketplaceTag key={market} market={market} />
                  ))}
                </div>
                {me.data && (
                  <ProductStatusHeader product={d.product} me={me.data} />
                )}
                {me.data?.permissions.includes("catalog.write") && (
                  <TagAssignment ids={[id]} summary />
                )}
              </div>
              <dl className="product-summary-numbers">
                {[
                  [
                    p.revenue,
                    <Value key="revenue" value={d.product.revenue} currency />,
                  ],
                  [p.units, <Value key="units" value={d.product.units} />],
                  [
                    p.price,
                    <Value key="price" value={d.product.price} currency />,
                  ],
                  [
                    p.stock,
                    <Value
                      key="stock"
                      interactive={false}
                      value={d.product.stock}
                      snapshotAt={d.product.stock_as_of}
                    />,
                  ],
                ].map(([label, value]) => (
                  <div key={String(label)}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              {me.data?.permissions.includes("mp_actions.write") && (
                <Button asChild>
                  <a href={`/factory?sku=${encodeURIComponent(id)}`}>
                    {factoryCopy.wizard}
                  </a>
                </Button>
              )}
            </div>
          </div>
          {me.data && <ProductPauseBanner product={d.product} me={me.data} />}
          <CustomFields entity="product" objectId={id} />
          <Tabs
            label={p.title}
            value={
              ["sales", "stocks"].includes(tab)
                ? "overview"
                : tab === "media"
                  ? "content"
                  : tab
            }
            onChange={setTab}
            items={[
              ["overview", p.overview],
              ["pulse", ms1.pulse],
              ["audit", auditCopy.tab],
              ["data", l1.data],
              ["content", l1.content],
              ["economics", l1.economics],
              ["quality", l1.documents],
              ["history", p.history],
            ].map(([value, label]) => ({ value, label }))}
          />
          {["overview", "sales", "stocks"].includes(tab) && (
            <Tabs
              label={l1.details}
              value={tab}
              onChange={setTab}
              items={[
                ["overview", p.overview],
                ["sales", p.sales],
                ["stocks", p.stocks],
              ].map(([value, label]) => ({ value, label }))}
            />
          )}
          {["content", "media"].includes(tab) &&
            me.data?.permissions.includes("design.read") && (
              <Tabs
                label={l1.content}
                value={tab}
                onChange={setTab}
                items={[
                  ["content", l1.content],
                  ["media", photoCopy.photo],
                ].map(([value, label]) => ({ value, label }))}
              />
            )}
          {tab === "history" && me.data && (
            <StatusHistory id={id} me={me.data} />
          )}
          {tab === "data" && me.data && <CatalogData id={id} me={me.data} />}
          {tab === "media" && me.data?.permissions.includes("design.read") && (
            <ProductPhotos sku={id} />
          )}
          {tab === "pulse" && <ProductPulse id={id} />}
          {tab === "audit" && me.data && <ProductAudit id={id} me={me.data} />}
          {tab === "overview" && (
            <>
              <SourceFreshness kinds={["stock"]} />
              <ScreenBlock id="summary" title={layoutCopy.summary}>
                <div className="kpi-grid">
                <Kpi
                  label={p.revenue}
                  explain={explain("revenue")}
                  value={<Value interactive={false} value={d.product.revenue} currency />}
                  hint={
                    <>
                      <RevenueBasis basis="operational" />{" "}
                      {d.product.revenue.reason || p.revenueHint}
                    </>
                  }
                />
                <Kpi
                  label={p.units}
                  explain={explain("units")}
                  value={<Value interactive={false} value={d.product.units} />}
                  hint={d.product.units.reason || p.period}
                />
                <Kpi
                  label={p.price}
                  value={<Value value={d.product.price} currency />}
                  hint={d.product.price.reason || d.product.price_basis}
                />
                <Kpi
                  label={p.stock}
                  explain={explain("stock")}
                  attention={kpiAttention(d.product.attention)}
                  value={
                    <Value
                      interactive={false}
                      value={d.product.stock}
                      snapshotAt={d.product.stock_as_of}
                    />
                  }
                  hint={[
                    d.product.stock_as_of
                      ? `${p.stockSnapshot} ${date(d.product.stock_as_of)}`
                      : null,
                    d.product.stock.reason,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                />
                {d.product.lost_revenue && <Kpi
                  label={finance ? ms1.lost : ms1.lostUnits}
                  hint={lossHint(d.product.lost_revenue, !!finance)}
                  attention={kpiAttention(d.product.lost_revenue.attention)}
                  explain={finance && d.product.lost_revenue.amount.value != null
                    ? lossRequest(d.lost_revenue_period, { sku: id, provider }) : undefined}
                  value={<LossValue value={d.product.lost_revenue} finance={!!finance} marked={false} />}
                />}
              </div>
              </ScreenBlock>
              <ScreenBlock
                id="details"
                title={blockTitle(p.offers, layoutCopy.details)}
              >
                <Card title={p.offers}>
                <div className="stack">
                  {(["wb", "ozon", "ym"] as const).map((market) => (
                    <div key={market} className="p4-offer">
                      <MarketplaceTag market={market} />
                      {d.offers.filter((o) => o.provider === market)
                          .length ? (
                        d.offers
                          .filter((o) => o.provider === market)
                          .map((o) => (
                            <dl className="live-facts" key={o.id}>
                              <div>
                                <dt>{p.external}</dt>
                                <dd>{o.external_id}</dd>
                              </div>
                              <div>
                                <dt>{p.article}</dt>
                                <dd>{o.article || p.noData}</dd>
                              </div>
                              <div>
                                <dt>{p.title}</dt>
                                <dd>{o.name || p.noData}</dd>
                              </div>
                            </dl>
                          ))
                      ) : (
                        <p className="muted">{p.offerMissing}</p>
                      )}
                    </div>
                  ))}
                </div>
              </Card>
              </ScreenBlock>
            </>
          )}
          {tab === "content" && (
            <>
              {me.data?.permissions.includes("content.read") && (
                <Button onClick={() => router.history.push(imagesHref(id))}>
                  {imagesCopy.title}
                </Button>
              )}
              <p className="section-note">{p.readOnly}</p>
              {d.differences.length > 0 && (
                <ScreenBlock
                  id="details-1"
                  title={blockTitle(p.differences, layoutCopy.details)}
                >
                  <Card title={p.differences}>
                  <ul>
                    {d.differences.map((diff) => (
                      <li key={diff.field}>
                        {diff.field}
                        <Badge tone="warning">{p.differences}</Badge>
                      </li>
                    ))}
                  </ul>
                </Card>
                </ScreenBlock>
              )}
              <div className="p4-content-grid">
                {(["wb", "ozon", "ym"] as const).map((market) => (
                  <ScreenBlock
                    id={`details-2-${String(market).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
                    key={market}
                    title={blockTitle(providerName(market), layoutCopy.details)}
                  >
                    <Card key={market} title={providerName(market)}>
                    {d.content.filter((c) => c.provider === market).length ? (
                      d.content
                        .filter((c) => c.provider === market)
                        .map((c) => (
                          <article className="stack" key={c.external_id}>
                            <small>{c.external_id}</small>
                            <h3
                              className={
                                d.differences.some(
                                  (diff) => diff.field === "Название",
                                )
                                  ? "p4-difference"
                                  : undefined
                              }
                            >
                              {c.name || p.noData}
                            </h3>
                            <h4>{p.description}</h4>
                            <p
                              className={`p4-description ${d.differences.some((diff) => diff.field === p.description) ? "p4-difference" : ""}`}
                            >
                              {c.description_text ??
                                c.description_reason ??
                                p.noContent}
                            </p>
                            <h4>{p.attributes}</h4>
                            {c.fields.length ? (
                              <dl className="live-facts">
                                {c.fields.map((f) => (
                                  <div
                                    key={f.label}
                                    className={
                                      d.differences.some(
                                        (diff) => diff.field === f.label,
                                      )
                                        ? "p4-difference"
                                        : undefined
                                    }
                                  >
                                    <dt>{f.label}</dt>
                                    <dd>{f.value ?? p.noData}</dd>
                                  </div>
                                ))}
                              </dl>
                            ) : (
                              <p>{p.noAttributes}</p>
                            )}
                            {c.issues.map((issue) => (
                              <p className="section-note" key={issue.code}>
                                {issue.title}: {issue.detail}
                              </p>
                            ))}
                          </article>
                        ))
                    ) : (
                      <p className="muted">{p.noContent}</p>
                    )}
                  </Card>
                  </ScreenBlock>
                ))}
              </div>
            </>
          )}
          {tab === "sales" && (
            <ScreenBlock
              id="details-3"
              title={blockTitle(
                period ? p.sales : p.sales90,
                layoutCopy.details,
              )}
            >
              <Card title={period ? p.sales : p.sales90}>
              <p className="muted">
                {date(d.sales_period.since)}–{date(d.sales_period.until)}
              </p>
              <SalesChart
                annotations={annotations}
                points={d.daily}
                finance={!!finance}
                label={period ? p.sales : p.sales90}
              />
              <div className="table-scroll" tabIndex={0}>
                <TableRows tableId="products.detail.sales" caption={period ? p.sales : p.sales90}
                    headings={
                      <>
                        <tr>
                      <th>{p.week}</th>
                      <th>{p.market}</th>
                      <th>{p.revenue}</th>
                      <th>{p.units}</th>
                    </tr>
                      </>
                    }
                  >
                    {d.weekly.map((w) => (
                      <tr key={`${w.day}:${w.provider}`}>
                        <td>{date(w.day)}</td>
                        <td>{providerName(w.provider)}</td>
                        <td>
                          <Value value={w.metrics.revenue} currency />
                        </td>
                        <td>
                          <Value value={w.metrics.units} />
                        </td>
                      </tr>
                    ))}
                  </TableRows>
                {!d.weekly.length && <p>{p.noSales}</p>}
              </div>
            </Card>
            </ScreenBlock>
          )}
          {tab === "stocks" && (
            <ScreenBlock
              id="details-4"
              title={blockTitle(p.stocks, layoutCopy.details)}
            >
              <Card title={p.stocks}>
              {d.stock_reason && <p>{d.stock_reason}</p>}
              <Suspense fallback={<Skeleton rows={4} />}>
                <Chart
                  id={`product.stock.${d.product.id}`}
                  label={p.stocks}
                  type="bar"
                  labels={d.stocks.map(
                    (s) => `${providerName(s.provider)} · ${s.warehouse}`,
                  )}
                  categoryIds={d.stocks.map((s) => s.provider)}
                  values={d.stocks.map((s) => number(s.quantity))}
                  unit={chartCopy.units}
                  basis={d.stock_reason ?? p.stockSnapshot}
                />
              </Suspense>
              <div className="table-scroll" tabIndex={0}>
                <TableRows tableId="products.detail.stock" caption={p.stocks}
                    headings={
                      <>
                        <tr>
                      <th>{p.market}</th>
                      <th>{p.warehouse}</th>
                      <th>{p.stock}</th>
                    </tr>
                      </>
                    }
                  >
                    {d.stocks.map((s) => (
                      <tr key={`${s.provider}:${s.warehouse}`}>
                        <td>{providerName(s.provider)}</td>
                        <td>
                          {s.warehouse === "Склад"
                            ? p.noWarehouse
                            : s.warehouse}
                        </td>
                        <td>
                          <Value
                            value={s.quantity}
                            snapshotAt={d.product.stock_as_of}
                          />
                        </td>
                      </tr>
                    ))}
                  </TableRows>
              </div>
            </Card>
            </ScreenBlock>
          )}
          {tab === "economics" && <>
            {me.data?.permissions.includes("price_economics.read") && <EconomicsRates key={id} skuId={id} />}
            {finance ? <Economics data={d} /> : <p>{p.financeDenied}</p>}
            {me.data?.permissions.includes("sales.read") && (
              <ScreenBlock id="price-floors" title={blockTitle(priceRules.floors, layoutCopy.details)}>
                <PriceFloors options={[{ id: d.product.id, name: d.product.name }]} />
              </ScreenBlock>
            )}
          </>}
          {tab === "quality" && (
            <>
              {me.data?.permissions.includes("compliance.read") ? (
                <ScreenBlock id="details-5" title={blockTitle(p.documents, layoutCopy.details)}>
                  <CatalogDocuments me={me.data} sku={id} />
                </ScreenBlock>
              ) : (
                <ScreenBlock
                  id="details-5"
                  title={blockTitle(p.documents, layoutCopy.details)}
                >
                  <Card title={p.documents}>
                  {d.quality.reason && <p>{d.quality.reason}</p>}
                  <div className="table-scroll" tabIndex={0}>
                    <TableRows tableId="products.detail.documents" caption={p.documents}
                        headings={
                          <>
                            <tr>
                          <th>{p.documents}</th>
                          <th>{p.number}</th>
                          <th>{p.effective}</th>
                          <th>{p.valid}</th>
                        </tr>
                          </>
                        }
                      >
                        {d.quality.documents.map((doc) => (
                          <tr key={doc.id}>
                            <td>{doc.kind_name}</td>
                            <td>{doc.number}</td>
                            <td>{date(doc.valid_from)}</td>
                            <td>{date(doc.valid_until)}</td>
                          </tr>
                        ))}
                      </TableRows>
                  </div>
                </Card>
                </ScreenBlock>
              )}
              <ScreenBlock
                id="details-6"
                title={blockTitle(p.checks, layoutCopy.details)}
              >
                <Card title={p.checks} aside={<ExplainValue request={explain("quality")} label={p.checks}>
                  {d.quality.checks.filter((row) => row.ok).length} / {d.quality.checks.length}
                </ExplainValue>}>
                {d.quality.checks.length ? (
                  <ul className="live-list">
                    {d.quality.checks.map((c) => (
                      <li key={c.key}>
                        <strong>{c.label}</strong>
                        <Badge tone={c.ok ? "success" : "warning"}>
                          {c.ok ? p.passed : p.needsWork}
                        </Badge>
                        <p>{c.note}</p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>{p.noChecks}</p>
                )}
              </Card>
              </ScreenBlock>
            </>
          )}
          {tab === "history" && (
            <ScreenBlock
              id="details-7"
              title={blockTitle(p.history, layoutCopy.details)}
            >
              <Card title={p.history}>
              <QueryState query={history} />
              {history.data &&
                (history.data.items.length ? (
                  <ol className="p4-timeline">
                    {history.data.items.map((h, i) => (
                      <li key={`${h.at}:${i}`}>
                        <time dateTime={h.at}>{date(h.at)}</time>
                        <strong>{h.text}</strong>
                        {h.actor && <small>{h.actor}</small>}
                        <ul>
                          {(h.lines ?? []).map((line, j) => (
                            <li key={j}>{line}</li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <EmptyState
                    title={l1.emptyHistory}
                    reason={p.noHistory.replace(/^нет данных:\s*/i, "")}
                    action={
                      <Button onClick={() => void history.refetch()}>
                        {c.reload}
                      </Button>
                    }
                  />
                ))}
              {history.data?.more && <p>{p.moreHistory}</p>}
            </Card>
            </ScreenBlock>
          )}
        </>
      )}
    </ScreenLayout>
  );
}

function Economics({ data: d }: { data: Detail }) {
  return (
    <>
      <Card title={p.economics}>
        <dl className="live-facts">
          {(
            [
              ["revenue", p.revenue],
              ["cogs", p.cogs],
              ["commission", p.commission],
              ["logistics", p.logistics],
              ["ads", p.ads],
              ["profit_known", p.profit],
              ["margin", p.margin],
            ] as const
          ).map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>
                <Value value={d.economics[key]} currency={key !== "margin"} />
              </dd>
            </div>
          ))}
        </dl>
      </Card>
      <PriceAdvice sku={d.product.id} />
      <Card title={p.costHistory}>
        {d.cost_reason && <p>{d.cost_reason}</p>}
        <div className="table-scroll" tabIndex={0}>
          <TableRows tableId="products.detail.cost-history" caption={p.costHistory}
            headings={
              <>
                <tr>
                <th>{p.effective}</th>
                <th>{p.version}</th>
                <th>{p.cost}</th>
                <th>{p.source}</th>
              </tr>
              </>
            }
          >
            {d.cost_history.map((c) => (
                <tr key={c.version}>
                  <td>{date(c.effective_on)}</td>
                  <td>{c.version}</td>
                  <td>
                    <Value value={c.unit_cost} currency /> / {c.unit}
                  </td>
                  <td>{c.source_ref}</td>
                </tr>
              ))}
            </TableRows>
        </div>
      </Card>
      <Card title={p.unitEconomics}>
        {!d.offer_economics.length && <p>{p.noEconomics}</p>}
        <div className="table-scroll" tabIndex={0}>
          <TableRows tableId="products.detail.economics" caption={p.unitEconomics}
            headings={
              <>
                <tr>
                <th>{p.market}</th>
                <th>{p.external}</th>
                <th>{p.price}</th>
                <th>{p.cost}</th>
                <th>{p.expenses}</th>
                <th>{p.profit}</th>
                <th>{p.margin}</th>
              </tr>
              </>
            }
          >
            {d.offer_economics.map((o) => (
                <tr key={o.offer_id}>
                  <td>{providerName(o.provider)}</td>
                  <td>{o.offer_id}</td>
                  <td>
                    <Value value={o.price} currency />
                  </td>
                  <td>
                    <Value value={o.unit_cost} currency />
                  </td>
                  <td>
                    <Value value={o.expenses} currency />
                  </td>
                  <td>
                    <Value value={o.profit} currency />
                  </td>
                  <td>
                    <Value value={o.margin} />
                  </td>
                </tr>
              ))}
            </TableRows>
        </div>
      </Card>
    </>
  );
}

function SalesChart({
  points,
  finance,
  annotations,
  label = p.sales90,
}: {
  points: Point[];
  finance: boolean;
  annotations?: Guidance["annotations"];
  label?: string;
}) {
  const days = [...new Set([...points.map((v) => v.day), ...(annotations ?? []).map(row => row.day)])].sort();
  const metrics = ["units", ...(finance ? ["revenue"] : [])].map((metric) => ({
    id: metric,
    label: metric === "units" ? p.units : p.revenue,
    data: {
      labels: days.map(date),
      dates: days,
      unit: metric === "units" ? chartCopy.units : p.rubles,
      series: (["wb", "ozon", "ym"] as const).map((provider) => ({
        id: provider,
        label: providerName(provider),
        values: days.map((day) => {
          const point = points.find(
            (v) => v.day === day && v.provider === provider,
          );
          return point ? number(point.metrics[metric]) : null;
        }),
      })),
    },
  }));
  return (
    <Suspense fallback={<Skeleton rows={5} />}>
      <Chart
        id="product.sales"
        annotations={annotations}
        label={label}
        values={metrics[0].data.series[0].values}
        metrics={metrics}
      />
    </Suspense>
  );
}

function ProductStatusHeader({
  product,
  me,
}: {
  product: Detail["product"];
  me: import("../../shell/model").Me;
}) {
  const reasons = useStatusReasons(me);
  return (
    <div className="sku-candidate-actions">
      <StatusBadge
        product={product}
        reason={
          product.status_reason_label ?? reasons.data?.find((r) => r.id === product.status_reason)?.label
        }
      />
      <StatusActions target={product} me={me} />
    </div>
  );
}
function ProductPauseBanner({
  product,
  me,
}: {
  product: Detail["product"];
  me: import("../../shell/model").Me;
}) {
  const reasons = useStatusReasons(me);
  return (
    <PauseBanner
      product={product}
      reason={product.status_reason_label ?? reasons.data?.find((r) => r.id === product.status_reason)?.label}
    />
  );
}
