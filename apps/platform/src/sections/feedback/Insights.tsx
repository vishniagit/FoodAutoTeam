import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense, useState } from "react";
import { TableRows } from "../../ui/TableRows";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Card, EmptyState, Kpi, Select, Toolbar,
  Skeleton,
} from "../../ui/primitives";
const Chart = lazy(() => import("../../ui/Chart"));
import { Context } from "../../lab/context";
import type { Me } from "../../shell/model";
import { date } from "../../lib/format";
import { f } from "./copy";
import { marketName, ratingSeries } from "./model";
export default function Insights({ me }: { me: Me }) {
  return (
    <Context.Provider
      value={{
        ...me.prefs,
        theme: document.documentElement.dataset.theme || "light",
        role: effectiveRoles(me)[0],
        chartPatterns: false,
        preference: () => {},
        productId: "",
        navigate: () => {},
        openProduct: () => {},
        inspect: () => {},
      }}
    >
      <InsightBody />
    </Context.Provider>
  );
}
function InsightBody() {
  const [days, setDays] = useState("90");
  const params = new URLSearchParams(location.search);
  const [period, setPeriod] = useState<string | undefined>(
    params.get("period") ?? undefined,
  );
  const provider = (params.get("provider") ?? "all") as "all" | "wb" | "ozon" | "ym";
  const query = useQuery({
    queryKey: ["platform", "feedback", "insights", days, period, provider],
    queryFn: () =>
      result(
        api.GET("/v3/feedback/insights", {
          params: { query: { days: Number(days), period, provider } },
        }),
      ),
    staleTime: 30_000,
  });
  const data = query.data;
  const { days: dates, series } = ratingSeries(data?.providers ?? []);
  return (
    <ScreenLayout page="feedback:insights" className="stack p11-insights">
      <Toolbar>
        <Select
          label={f.period}
          value={days}
          onChange={(v) => {
            setDays(v);
            setPeriod(undefined);
          }}
          options={[
            { value: "30", label: f.days30 },
            { value: "90", label: f.days90 },
            { value: "365", label: f.days365 },
          ]}
        />
        <small className="muted">{f.analyticsHint}</small>
      </Toolbar>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {data && (
        <>
          <ScreenBlock id="summary" title={layoutCopy.summary}>
            <SourceFreshness kinds={["feedback"]} providers={provider === "all" ? undefined : [provider]} />
            <div className="kpi-grid">
            {data.providers.map((p) => (
              <Kpi
                aggregation="none"
                seriesId={p.provider}
                key={p.provider}
                label={`${marketName(p.provider)} · ${f.average}`}
                value={
                  p.average == null ? (
                    <span title={data.reason ?? f.analyticsHint}>
                      {f.unknown}
                    </span>
                  ) : (
                    p.average.replace(".", ",")
                  )
                }
                hint={`${f.count}: ${p.count} · ${f.unanswered}: ${p.unanswered}`}
                values={p.rating_trend.map((v) =>
                  v.average == null ? null : Number(v.average),
                )}
                trendLabels={p.rating_trend.map((v) => date(v.day))}
                unit={f.ratingUnit}
              />
            ))}
          </div>
            {!period && <div className="row">
              {data.providers.filter((p) => p.count).map((p) => (
                <span key={p.provider}>{marketName(p.provider)} · {f.count}{" "}
                  <ExplainValue request={countRequest("feedback", { provider: p.provider, kind: "review", history_days: Number(days) })}>
                    {p.count}
                  </ExplainValue>{" · "}{f.unanswered}{" "}
                  <ExplainValue request={countRequest("feedback", { provider: p.provider, kind: "review", history_days: Number(days), open_only: true })}>
                    {p.unanswered}
                  </ExplainValue>
                </span>
              ))}
            </div>}
          </ScreenBlock>
          <ScreenBlock
            id="details"
            title={blockTitle(f.ratingTrend, layoutCopy.details)}
          >
            <Card title={f.ratingTrend}>
            {dates.length ? (
              <Suspense fallback={<Skeleton rows={5} />}>
                  <Chart
                    id="feedback.ratings"
                aggregation="none"
                label={f.ratingTrend}
                values={series[0]?.values ?? []}
                labels={dates.map(date)}
                series={series}
                unit={f.ratingUnit}
                  />
                </Suspense>
              ) : (
              <EmptyState
                title={f.noData}
                reason={data.reason ?? f.analyticsHint}
              />
            )}
          </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-1"
            title={blockTitle(f.share, layoutCopy.details)}
          >
            <Card title={f.share}>
            {data.providers.some((p) => p.count > 0) ? (
              <Suspense fallback={<Skeleton rows={5} />}>
                  <Chart
                    id="feedback.share"
                aggregation="none"
                label={f.share}
                type="bar"
                values={data.providers.map((p) =>
                  p.unanswered_share == null
                    ? null
                    : Number(p.unanswered_share),
                )}
                labels={data.providers.map((p) => marketName(p.provider))}
                categoryIds={data.providers.map((p) => p.provider)}
                unit="%"
                  />
                </Suspense>
              ) : (
              <EmptyState
                title={f.noData}
                reason={data.reason ?? f.analyticsHint}
              />
            )}
          </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-2"
            title={blockTitle(f.themes, layoutCopy.details)}
          >
            <Card title={f.themes}>
              <ul>
                {(data.top_themes ?? []).map((r, i) => (
                  <li key={i}>
                    {String(r.title)}: {String(r.count)} (
                    {Number(r.delta) > 0 ? "+" : ""}
                    {String(r.delta)})
                  </li>
                ))}
              </ul>
            </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-3"
            title={blockTitle(f.complaints, layoutCopy.details)}
          >
            <Card title={f.complaints}>
              {
                <div
                  className="table-scroll"
                tabIndex={0}
                role="region"
                aria-label={f.complaints}
              >
                <TableRows
                    emptyState={
                      <EmptyState
                        title={f.noData}
                reason={data.reason ?? f.analyticsHint}
                      />
                    }
                    tableId="feedback.complaints" caption={f.complaints}
                    headings={
                      <>
                        <tr>
                      <th scope="col">{f.product}</th>
                      <th scope="col">{f.count}</th>
                      <th scope="col">{f.themes}</th>
                    </tr>
                      </>
                    }
                  >
                    {data.products.map((p, i) => (
                      <tr key={String(p.sku_id ?? i)}>
                        <th scope="row">{String(p.name ?? f.noData)}</th>
                        <td className="numeric">
                          {String(p.count ?? f.unknown)}
                        </td>
                        <td>
                          {p.themes &&
                          typeof p.themes === "object" &&
                          !Array.isArray(p.themes)
                            ? Object.entries(p.themes)
                                .map(
                                  ([k, v]) =>
                                    `${f.themeNames[k] ?? k}: ${String(v)}`,
                                )
                                .join(" · ") || f.unknown
                            : f.unknown}
                        </td>
                      </tr>
                    ))}
                  </TableRows>
                </div>
              }
            </Card>
          </ScreenBlock>
          {data.reason && <p className="section-note">{data.reason}</p>}
        </>
      )}
    </ScreenLayout>
  );
}
