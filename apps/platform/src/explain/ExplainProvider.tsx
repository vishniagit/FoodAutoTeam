import { ChevronLeft, ChevronRight } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import { DrillLink } from "../experience/Navigation";
import { date, oneDecimal } from "../lib/format";
import { AttentionMark, attentionTitle } from "../ui/Attention";
import { SidePanel } from "../ui/SidePanel";
import { Button, PageHeader, Skeleton } from "../ui/primitives";
import { ExplainContext } from "./context";
import { explainCopy as t } from "./copy";
import { AttentionFilter, useAttentionFilter } from "./AttentionFilter";
import { back, step, visibleFormula, type ExplainRequest, type Explanation, type Path } from "./model";
import "./explain.css";

const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
// Money always has kopecks, as everywhere else in the app: «3 000,30 ₽», not «3 000,3 ₽».
const money = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function number(value?: string | number | null, unit = "", promo = false) {
  if (value == null) return t.noData;
  if (promo && unit === "%") return `${oneDecimal(value)}\u00a0%`;
  return `${(unit === "₽" ? money : format).format(Number(value))}${unit ? " " + unit : ""}`;
}

function readable(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? date(value) : value;
}

function period(window: Explanation["period"]) {
  return window.since === window.until ? date(window.since) : `${date(window.since)} – ${date(window.until)}`;
}

export function ExplainProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState<{ route: string; request: ExplainRequest } | null>(null);
  const route = useRouterState({ select: (state) => state.location.href });
  const request = route === current?.route ? current.request : null;
  return (
    <ExplainContext.Provider value={(request) => setCurrent({ route, request: { ...request, path: request.path ?? [] } })}>
      {children}
      {request && (
        <ExplainPanel
          request={request}
          close={() => setCurrent(null)}
          setPath={(path) => setCurrent({ route, request: { ...request, path } })}
        />
      )}
    </ExplainContext.Provider>
  );
}

function ExplainPanel({ request, close, setPath }: {
  request: ExplainRequest;
  close: () => void;
  setPath: (path: Path) => void;
}) {
  const path = request.path ?? [];
  const query = useQuery({
    queryKey: ["explain", request],
    queryFn: async ({ signal }) => {
      const result = await api.POST("/v3/explain", { body: request, signal });
      if (result.data) return result.data;
      const error = result.error as { detail?: unknown } | undefined;
      throw new Error(typeof error?.detail === "string" ? error.detail : t.error);
    },
    retry: false,
    staleTime: 0,
  });
  return (
    <SidePanel open close={close} title={t.why} description={t.description} className="object-inspector explain-panel">
      <div className="explain-content stack">
        {query.isPending && <div role="status" aria-label={t.loading}><Skeleton rows={5} /></div>}
        {query.error && <p role="alert">{query.error.message}</p>}
        {query.data && <ExplanationContent key={JSON.stringify(path)} data={query.data} source={request.source} path={path} setPath={setPath} />}
      </div>
    </SidePanel>
  );
}

function ExplanationContent({ data, source, path, setPath }: {
  data: Explanation;
  source: ExplainRequest["source"];
  path: Path;
  setPath: (path: Path) => void;
}) {
  const formula = visibleFormula(data);
  const promo = source === "promo_margin";
  return (
    <>
      {path.length > 0 && (
        <nav aria-label={t.description} className="explain-crumbs">
          <Button variant="ghost" size="compact" className="explain-back" icon={<ChevronLeft size={16} aria-hidden="true" />}
            onClick={() => setPath(back(path))}>{t.back}</Button>
          <ol>
            <li><Button variant="ghost" size="compact" onClick={() => setPath([])}>{t.root}</Button></li>
            {(data.breadcrumbs ?? []).map((label, index) => (
              <li key={index}>
                <ChevronRight size={14} aria-hidden="true" className="explain-crumb-sep" />
                {index === data.breadcrumbs!.length - 1
                  ? <span aria-current="step">{readable(label)}</span>
                  : <Button variant="ghost" size="compact" onClick={() => setPath(back(path, index + 1))}>{readable(label)}</Button>}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <section className="explain-section">
        <PageHeader level={2} subtitle="" title={data.label} />
        <strong className="explain-amount numeric">{number(data.value, data.unit, promo)}</strong>
        <p>{period(data.period)}</p>
        {!!data.filters?.length && <p className="muted">{t.filters} · {data.filters.join(" / ")}</p>}
        {data.previous_period && (
          <p className="muted">{t.previous} · {period(data.previous_period)} · {number(data.previous, data.unit)}</p>
        )}
        {data.delta != null && (
          <p>{t.change} · {number(data.delta, data.unit)}{data.delta_percent != null && ` (${number(data.delta_percent, t.percent)})`}</p>
        )}
      </section>
      {!!formula.length && (
        <section className="explain-section">
          <PageHeader level={2} subtitle="" title={t.formula} />
          <p>
            {formula.map((part, index) => (
              <span key={index}>
                {index > 0 && ` ${part.operator} `}{!index && part.operator === "−" ? "− " : ""}
                {readable(part.label)} <b className="numeric">{number(part.value, part.unit ?? data.unit, promo)}</b>
              </span>
            ))}
            {formula.length > 1 && data.value != null && <> = <strong className="numeric">{number(data.value, data.unit, promo)}</strong></>}
          </p>
          {!!data.facts?.length && <dl className="explain-facts">
            {data.facts.map((fact) => <div key={fact.label}>
              <dt>{readable(fact.label)}</dt>
              <dd className="numeric">{number(fact.value, fact.unit ?? data.unit)}</dd>
            </div>)}
          </dl>}
        </section>
      )}
      {!data.hidden && data.breakdown && <Contributors data={data} choose={(key) => setPath(step(path, data.breakdown!.dimension, key))} />}
      {!data.hidden && data.rows && (
        <section className="explain-section">
          <PageHeader level={2} subtitle="" title={t.rows} />
          {!data.rows.total && <p>{t.noData}</p>}
          <ul className="explain-list">
            {data.rows.items.map((row) => (
              <li className="explain-row" key={row.key}>
                <div>
                  {row.href ? <DrillLink compact href={row.href} title={row.label}>{row.label}</DrillLink> : row.label}
                  <span className="muted explain-meta">{row.day ? date(row.day) + " · " : ""}{row.source}</span>
                </div>
                <span className="numeric">{number(row.value, row.unit ?? data.unit)}</span>
              </li>
            ))}
          </ul>
          {data.rows.total > data.rows.items.length && <p>{t.more(data.rows.total - data.rows.items.length)}</p>}
          {data.rows.href && <DrillLink compact href={data.rows.href} title={t.openAll} />}
        </section>
      )}
      {!!data.attention?.length && (
        <section className="explain-section">
          <PageHeader level={2} subtitle="" title={t.warning} />
          {data.attention.map((rule) => (
            <p key={rule.rule}><AttentionMark level={rule.level} title={attentionTitle(rule)}>{t[rule.level]}</AttentionMark>{" "}
              {rule.text}. {t.threshold} {number(rule.threshold)}. {t.actual} {number(rule.actual)}.</p>
          ))}
        </section>
      )}
      {([[t.source, data.freshness], [t.gaps, data.gaps]] as const).map(([title, list]) => !!list?.length && (
        <section className="explain-section" key={title}>
          <PageHeader level={2} subtitle="" title={title} />
          <ul className="explain-list">
            {list.map((row, index) => (
              <li key={index}>
                {row.href ? <DrillLink compact href={row.href} title={row.text}>{row.text}</DrillLink> : row.text}
                {row.updated_at && <span className="muted explain-meta">{new Date(row.updated_at).toLocaleString("ru-RU")}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Contributors({ data, choose }: { data: Explanation; choose: (key: string | null) => void }) {
  const [expanded, expand] = useState(false);
  const breakdown = data.breakdown!;
  const filtered = useAttentionFilter(breakdown.items, (row) => !!row.attention);
  const items = filtered.rows.slice().sort((a, b) => Math.abs(Number(b.value)) - Math.abs(Number(a.value)));
  const hidden = items.slice(10);
  const add = (field: "value" | "share" | "delta") =>
    hidden.every((row) => row[field] != null) ? hidden.reduce((sum, row) => sum + Number(row[field]), 0) : null;
  const max = Math.max(1, ...items.map((row) => Math.abs(Number(row.value))));
  const comparable = data.previous != null && data.delta != null && breakdown.reconciled === true &&
    items.every((row) => row.delta != null) &&
    Math.abs(items.reduce((sum, row) => sum + Number(row.delta), 0) - Number(data.delta)) < 0.005;
  const shown = expanded ? items : items.slice(0, 10);
  return (
    <section className="explain-section">
      <PageHeader level={2} subtitle="" title={breakdown.label} />
      <AttentionFilter {...filtered.controls} />
      <ul className="explain-list">
        {shown.map((row) => (
          <li key={row.key ?? "null"} className="explain-contributor">
            <div className="explain-row">
              {row.next ? <button type="button" className="explain-value" title={t.why} onClick={() => choose(row.key)}>{readable(row.label)}</button> : readable(row.label)}
              <span className="numeric">{number(row.value, data.unit)}</span>
            </div>
            {row.value != null && (
              <div className="explain-track" aria-hidden="true">
                <div className="explain-bar" data-negative={Number(row.value) < 0} style={{ width: `${Math.abs(Number(row.value)) * 100 / max}%` }} />
              </div>
            )}
            <div className="explain-row explain-meta muted">
              {row.share != null && <span>{number(row.share, t.percent)}</span>}
              {row.delta != null && <span>Δ {number(row.delta, data.unit)}</span>}
              {row.numerator != null && <span>{t.numerator} {number(row.numerator)}</span>}
              {row.denominator != null && <span>{t.denominator} {number(row.denominator)}</span>}
              {row.contribution != null && <span>{t.impact} {number(row.contribution, data.unit)}</span>}
              {row.attention && <AttentionMark level={row.attention.level} title={attentionTitle(row.attention)}>{t[row.attention.level]}</AttentionMark>}
            </div>
          </li>
        ))}
        {!!hidden.length && <li className="explain-row">
          <button type="button" className="explain-value" aria-expanded={expanded} onClick={() => expand(!expanded)}>
            {expanded ? t.hideOther : `${t.other} (${hidden.length})`}
          </button>
          {!expanded && breakdown.reconciled && <span className="numeric">{number(add("value"), data.unit)} · {number(add("share"), t.percent)}</span>}
        </li>}
      </ul>
      {!filtered.controls.only && comparable && (
        <Waterfall data={data} changes={[
          ...shown.map(({ label, delta }) => [label, Number(delta)] as const),
          ...(!expanded && hidden.length ? [[t.other, Number(add("delta"))] as const] : []),
        ]} />
      )}
    </section>
  );
}

function Waterfall({ data, changes }: { data: Explanation; changes: ReadonlyArray<readonly [string, number]> }) {
  let running = Number(data.previous);
  const bars = [{ label: t.old, start: 0, end: running, amount: running }, ...changes.map(([label, amount]) => {
    const start = running;
    running += amount;
    return { label, start, end: running, amount };
  }), { label: t.current, start: 0, end: Number(data.value), amount: Number(data.value) }];
  const min = Math.min(0, ...bars.flatMap((bar) => [bar.start, bar.end]));
  const max = Math.max(0, ...bars.flatMap((bar) => [bar.start, bar.end]));
  const scale = 100 / Math.max(1, max - min);
  return (
    <div className="explain-section">
      <PageHeader level={2} subtitle="" title={t.change} />
      <ul className="explain-list">
        {bars.map(({ label, start, end, amount }, index) => (
          <li key={index}>
            <div className="explain-row"><span>{readable(label)}</span><span className="numeric">{number(amount, data.unit)}</span></div>
            <div className="explain-track" aria-hidden="true">
              <div className="explain-bar" data-negative={amount < 0}
                style={{ marginInlineStart: `${(Math.min(start, end) - min) * scale}%`, width: `${Math.abs(end - start) * scale}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
