import { ExplainValue } from "../explain/ExplainValue";
import type { ExplainRequest } from "../explain/model";
import { BlockMenuHint } from "./BlockMenuHint";
import { c } from "../i18n/real";
import { msg, fmt } from "../i18n/ru";
import { Suspense, useLayoutEffect, useRef, type ReactNode } from "react";
import { AnimatedNumber, KpiNumberScope } from "./AnimatedNumber";
import * as SparkPopover from "@radix-ui/react-popover";
import { AttentionIcon, AttentionMark, type AttentionLevel } from "./Attention";
import { Delta } from "./indicators";
import { Card, DetailedChart } from "./cards";
import { Skeleton } from "./layout-controls";

export function Sparkline({
  values,
  labels,
  unit = msg("chart_unit_money"),
  compact = false,
  id,
  label,
  grain,
  aggregation,
  seriesId,
}: {
  aggregation?: import("./chart-model").ChartDataset["aggregation"];
  seriesId?: string;
  grain?: "day" | "week" | "month";
  id?: string;
  label?: string;
  values: (number | null)[];
  labels?: string[];
  unit?: string;
  compact?: boolean;
}) {
  const finite = values.filter(
    (v): v is number => v !== null && Number.isFinite(v),
  );
  const max = finite.length ? Math.max(...finite) : 0,
    min = finite.length ? Math.min(...finite) : 0;
  const y = (value: number) =>
    max === min ? 18 : 32 - ((value - min) / (max - min)) * 28;
  const paths: string[] = [];
  let segment = "";
  values.forEach((v, i) => {
    if (v === null || !Number.isFinite(v)) {
      if (segment) paths.push(segment);
      segment = "";
    } else
      segment += `${segment ? " L" : "M"} ${((i * 120) / Math.max(values.length - 1, 1)).toFixed(2)} ${y(v).toFixed(2)}`;
  });
  if (segment) paths.push(segment);
  const lastIndex = values.reduce<number>(
    (last, value, index) =>
      value === null || !Number.isFinite(value) ? last : index,
    -1,
  );
  const lastX = (lastIndex * 120) / Math.max(values.length - 1, 1);
  const lastY = y(values[lastIndex] ?? 0);
  const graphic = (
    <svg
      className={`sparkline ${compact ? "sparkline-compact" : ""}`}
      style={{
        color:
          seriesId === "negative"
            ? "var(--danger)"
            : seriesId === "positive"
              ? "var(--success)"
              : seriesId && ["wb", "ozon", "ym"].includes(seriesId)
                ? `var(--mp-${seriesId})`
                : "var(--accent)",
      }}
      data-market={
        seriesId && ["wb", "ozon", "ym"].includes(seriesId)
          ? seriesId
          : undefined
      }
      viewBox="-8 -4 136 44"
      aria-hidden="true"
    >
      {values.every((v) => v !== null) &&
        paths.map((d, i) => (
          <path
            key={`fill-${i}`}
            d={`${d} L 120 36 L 0 36 Z`}
            className="sparkline-fill"
            stroke="none"
          />
        ))}
      {paths.map((d, i) => (
        <path
          key={i}
          d={d}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeDasharray={
            seriesId === "ozon" ? "8 3" : seriesId === "ym" ? "3 3" : undefined
          }
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
      {lastIndex >= 0 && (
        <g fill="currentColor" stroke="var(--surface)" strokeWidth="2">
          {seriesId === "ozon" ? (
            <rect x={lastX - 6} y={lastY - 6} width={12} height={12} />
          ) : seriesId === "ym" ? (
            <polygon
              points={`${lastX},${lastY - 7} ${lastX + 7},${lastY + 6} ${lastX - 7},${lastY + 6}`}
            />
          ) : (
            <circle cx={lastX} cy={lastY} r={6} />
          )}
        </g>
      )}
    </svg>
  );
  return (
    <SparkPopover.Root>
      <SparkPopover.Trigger asChild>
        <button
          className="sparkline-control"
          style={
            seriesId && ["wb", "ozon", "ym"].includes(seriesId)
              ? { color: `var(--mp-${seriesId})` }
              : undefined
          }
          aria-label={
            label ??
            (unit.includes(c.weekKey) || grain === "week"
              ? c.trendWeeks
              : fmt("sparkline_days", values.length))
          }
        >
          {graphic}
        </button>
      </SparkPopover.Trigger>
      <SparkPopover.Portal>
        <SparkPopover.Content
          className="popover sparkline-data"
          sideOffset={8}
          collisionPadding={8}
          aria-label={label ?? msg("chart_data")}
        >
          <Suspense fallback={<Skeleton rows={4} />}>
            <DetailedChart
              id={id}
              label={label ?? msg("chart_data")}
              aggregation={aggregation}
              series={
                seriesId
                  ? [
                      {
                        id: seriesId,
                        label: label ?? msg("chart_data"),
                        values,
                      },
                    ]
                  : undefined
              }
              values={values}
              labels={labels}
              unit={unit}
              grain={grain ?? (/нед/.test(unit) ? "week" : undefined)}
            />
          </Suspense>
        </SparkPopover.Content>
      </SparkPopover.Portal>
    </SparkPopover.Root>
  );
}

export function Kpi({
  label,
  value,
  change,
  values,
  trendLabels,
  hint,
  hintTitle,
  unit,
  aggregation,
  seriesId,
  href,
  navigate,
  evidence,
  inverse,
  attention,
  attentionIconOnly,
  note,
  explain,
}: {
  explain?: ExplainRequest;
  /** H18: a rise is bad for this measure (returns). */
  inverse?: boolean;
  /** V25: the tile needs action — value in the status colour plus an icon and a word. */
  attention?: { level: AttentionLevel; label: string; title?: string };
  attentionIconOnly?: boolean;
  /** V25: what period or object the value is for, shown in the comparison row of a tile without a comparison. */
  note?: string;
  evidence?: import("./BlockMenu-model").BlockEvidence;
  aggregation?: import("./chart-model").ChartDataset["aggregation"];
  seriesId?: string;
  href?: string;
  navigate?: (path: string) => void;
  label: string;
  value: ReactNode;
  change?: number | null;
  values?: (number | null)[];
  trendLabels?: string[];
  hint?: ReactNode;
  hintTitle?: string;
  unit?: string;
}) {
  // H17 §5: one anatomy for every tile — label, value, change + sparkline,
  // footnote. The change row is reserved even without data, so tiles line up.
  const footnote = hint ?? (change != null ? c.previous : null);
  const valueRef = useRef<HTMLElement>(null);
  useKpiFit(valueRef);
  return (
    <Card className="kpi" attention={attention?.level} blockMenu={{ title: label, kind: "kpi", href, evidence }}>
      {href && (
        <a
          className="kpi-link"
          href={href}
          aria-label={label}
          onClick={(event) => {
            if (
              navigate &&
              !event.ctrlKey &&
              !event.metaKey &&
              !event.shiftKey &&
              !event.altKey &&
              event.button === 0
            ) {
              event.preventDefault();
              navigate(href);
            }
          }}
        />
      )}
      <BlockMenuHint title={label}><span className="kpi-label" title={label}>{label}</span></BlockMenuHint>
      <strong className="kpi-value" ref={valueRef}>
        <KpiNumberScope.Provider value>
          <ExplainValue request={explain} label={label}>
          {typeof value === "number" ? (
            <AnimatedNumber
              value={value}
              format={(n) =>
                new Intl.NumberFormat("ru-RU", {
                  maximumFractionDigits: 2,
                }).format(n)
              }
            />
          ) : (
            value
          )}
          </ExplainValue>
        </KpiNumberScope.Provider>
      </strong>
      <div className="kpi-bottom kpi-trend">
        {(attention || note) && change == null && !values && !attentionIconOnly && (
          <div className="kpi-comparison">
            {attention ? (
              <AttentionMark level={attention.level} title={attention.title}>
                {note ? `${attention.label} ${note}` : attention.label}
              </AttentionMark>
            ) : (
              <span className="kpi-note">{note}</span>
            )}
          </div>
        )}
        {(change != null || values || attention && attentionIconOnly) && (
          <div className="kpi-comparison">
            {change != null ? <Delta value={change} inverse={inverse} /> : <span />}
            {/* Beside a change and a sparkline there is no room for words: the icon carries the level, the
                rule is in the tooltip and the accessible name; the tile itself already has the stripe and colour. */}
            {attention && (
              <span className="kpi-attention" role="img" aria-label={attention.label} title={attention.title ?? attention.label}>
                <AttentionIcon level={attention.level} />
              </span>
            )}
            {values && (
              <Sparkline
                aggregation={aggregation}
                seriesId={seriesId}
                values={values}
                labels={trendLabels}
                unit={unit}
                label={label}
              />
            )}
          </div>
        )}
      </div>
      <small
        className="kpi-service"
        title={hintTitle ?? (typeof hint === "string" ? hint : undefined)}
      >
        {footnote}
      </small>
    </Card>
  );
}

/**
 * F21 (V20 №15): exact amounts are never cut. When a value does not fit its
 * tile, the whole KPI row switches to one tile per line (`data-fit="single"`
 * on `.kpi-grid`) and returns once the row is wider than where it overflowed.
 */
function useKpiFit(value: { current: HTMLElement | null }) {
  useLayoutEffect(() => {
    const element = value.current;
    const grid = element?.closest<HTMLElement>(".kpi-grid");
    if (!element || !grid || typeof ResizeObserver === "undefined") return;
    const check = () => {
      const width = grid.clientWidth;
      if (!width) return;
      if (grid.dataset.fit === "single") {
        if (width > Number(grid.dataset.fitWidth || 0) + 48) {
          delete grid.dataset.fit;
          delete grid.dataset.fitWidth;
        }
        return;
      }
      if (element.scrollWidth > element.clientWidth + 1) {
        grid.dataset.fit = "single";
        grid.dataset.fitWidth = String(width);
      }
    };
    const resize = new ResizeObserver(check);
    resize.observe(grid);
    resize.observe(element);
    const text =
      typeof MutationObserver === "undefined" ? undefined : new MutationObserver(check);
    text?.observe(element, { childList: true, subtree: true, characterData: true });
    check();
    return () => {
      resize.disconnect();
      text?.disconnect();
    };
  }, [value]);
}
