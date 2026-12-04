import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { layoutCopy } from "../../experience/layout-copy";
import type { ReactNode } from "react";
import { BlockMenu } from "../../ui/BlockMenu";
import { catalogBlock } from "../../experience/block-catalog";
import { useQuery } from "@tanstack/react-query";
import { BarChart3 } from "lucide-react";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { snapshotRefresh } from "../../api/resilience";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Card, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { DrillLink } from "../../experience/Navigation";
import { queryParams, defaults, type Filters } from "./model";
import { a7, analysisCopy, analysisPlain } from "./analyses-copy";
import { keepNumbers } from "../../lib/format";
import { t } from "./copy";
import "./analyses.css";
export type Analysis = components["schemas"]["AnalysisItem"];
export function notable(items: Analysis[]) {
  // Actionable risk counts first, then available answers. Stable server order
  // breaks ties so the home block doesn't jump on every render.
  const score = (r: Analysis) =>
    (r.status === "unavailable" ? -1 : 0) +
    (["turnover", "forecast", "ads", "competition"].includes(r.id)
      ? Math.max(
          0,
          ...r.numbers
            .filter((n) => n.unit !== "%" && n.value != null)
            .map((n) => Number(n.value)),
        )
      : 0);
  return [...items].sort((a, b) => score(b) - score(a)).slice(0, 3);
}
export function useAnalyses(
  filters = defaults,
  threshold = 90,
  enabled = true,
) {
  const params = queryParams(filters);
  const provider = params.provider,
    since = "since" in params ? params.since : undefined,
    until = "until" in params ? params.until : undefined,
    relative = "relative" in params ? params.relative : undefined;
  return useQuery({
    ...snapshotRefresh,
    queryKey: [
      "platform",
      "analyses",
      { since, until, relative, provider, threshold },
    ],
    enabled,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/insights/analyses", {
          params: { query: { since, until, relative, provider, threshold } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
}
export function AnalysisCards({ items, single = false }: { items: Analysis[]; single?: boolean }) {
  return (
    <div className={single ? "analysis-single" : "analysis-grid"}>
      {items.map((item) => {
        const plain = analysisPlain[item.id];
        const practical = plain?.action;
        return (
          <BlockMenu key={item.id} block={catalogBlock("insights", item.id, item.title)} href={item.href} evidence={{ basis: item.basis, reason: item.reason, complete: item.status === "ok",
            }}
          >
            <div className="block-analysis-host">
              <article className={`analysis-card analysis-${item.status}`} aria-label={plain?.question ?? item.question}>
                <span className="analysis-card-top">
                  <BarChart3 size={20} aria-hidden="true" />
                  <span>{item.title}</span>
                </span>
                <strong className="analysis-question" title={plain?.question ?? item.question}>{plain?.question ?? item.question}</strong>
                {plain?.why && <p className="analysis-why">{plain.why}</p>}
                <p className="analysis-answer" title={item.answer}>{keepNumbers(item.answer)}</p>
                {item.spark && item.spark.length > 1 && (
                  <MiniTrend values={item.spark} />
                )}
                {item.status !== "ok" && (
                  <small
                    className="analysis-status"
                    title={`${item.status === "partial" ? a7.partial : a7.unavailable}: ${item.reason}`}
                  >
                    {item.status === "partial" ? a7.partial : a7.unavailable}:{" "}
                    {item.id === "forecast" && item.status === "unavailable"
                      ? "Для прогноза нужны продажи за последние 28 дней и актуальные остатки."
                      : item.id === "margin"
                        ? "Не хватает начислений, себестоимости или расходов на рекламу по части площадок."
                        : item.status === "partial" ? analysisCopy.partialPlain
                          : item.id === "competition" ? analysisCopy.noCompetitors : analysisCopy.unavailablePlain}
                  </small>
                )}
                <details className="analysis-how">
                  <summary>{analysisCopy.how}</summary>
                  <p>{item.reason}</p>
                  <p className="analysis-basis">{item.basis}</p>
                </details>
                <span className="analysis-actions">
                  <DrillLink href={item.href} title={plain?.question ?? item.title} className="analysis-open">
                    {item.status === "unavailable" && item.id === "competition"
                      ? a7.competition
                      : a7.open}
                  </DrillLink>
                  {practical && (
                    <DrillLink href={practical.href} title={practical.label} className="analysis-practical">
                      {practical.label}
                    </DrillLink>
                  )}
                </span>
              </article>
            </div>
          </BlockMenu>
        );
      })}
    </div>
  );
}
function MiniTrend({ values }: { values: (string | null)[] }) {
  const numbers = values.map((v) => Number(v)),
    low = Math.min(...numbers),
    span = Math.max(...numbers) - low || 1;
  return (
    <svg
      className="analysis-spark"
      aria-hidden="true"
      viewBox="0 0 240 40"
      preserveAspectRatio="none"
    >
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
        points={numbers
          .map(
            (n, i) =>
              `${(i / (numbers.length - 1)) * 232 + 4},${36 - ((n - low) / span) * 32}`,
          )
          .join(" ")}
      />
    </svg>
  );
}
export default function Analyses({
  filters,
  set,
  above,
}: {
  filters: Filters;
  set: (patch: Partial<Filters>) => void;
  above?: ReactNode;
}) {
  const [threshold, changeThreshold] = useThreshold();
  const query = useAnalyses(filters, threshold);
  return (
    <ScreenLayout page="insights:analyses" className="stack dashboard-gap">
      <div className="insight-filters">
        <PeriodPicker
          label={t.period}
          mode="period"
          value={filters.period}
          onChange={(period) => set({ period })}
        />
        <Select
          label={t.provider}
          value={filters.provider}
          onChange={(provider) =>
            set({ provider: provider as Filters["provider"] })
          }
          options={[
            { value: "all", label: t.all },
            { value: "wb", label: "WB" },
            { value: "ozon", label: "Ozon" },
            { value: "ym", label: "Яндекс Маркет" },
          ]}
        />
        <Select
          label={a7.threshold}
          value={String(threshold)}
          onChange={(value) => changeThreshold(Number(value))}
          options={[60, 90, 120, 180].map((n) => ({
            value: String(n),
            label: String(n),
          }))}
        />
      </div>
      <QueryState query={query} />
      <p className="muted analysis-intro">{analysisCopy.intro}</p>
      {above && <ScreenBlock id="signals" title={layoutCopy.signals}>{above}</ScreenBlock>}
      {query.data?.items.map(item => (
        <ScreenBlock key={item.id} id={item.id} title={item.title} defaultWidth="third"
          evidence={{basis: item.basis, reason: item.reason, complete: item.status === "ok"}}>
          <AnalysisCards single items={[item]} />
        </ScreenBlock>
      ))}
    </ScreenLayout>
  );
}
import { useScreenState } from "../../experience/Navigation";
function useThreshold() {
  return useScreenState("threshold", 90);
}
export function AnalysesHome({ enabled }: { enabled: boolean }) {
  const query = useAnalyses(defaults, 90, enabled);
  if (!enabled) return null;
  return (
    <Card
      title={a7.title}
      footer={<DrillLink href="/insights?tab=analyses" title={a7.all} />}
    >
      <p className="muted small analysis-intro">{analysisCopy.intro}</p>
      <QueryState query={query} />
      {query.data && <AnalysisCards items={notable(query.data.items)} />}
    </Card>
  );
}
