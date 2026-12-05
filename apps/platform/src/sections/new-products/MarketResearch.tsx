import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Search } from "lucide-react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { Badge, Button, Select } from "../../ui/primitives";
import { ir23 } from "../../i18n/ir23";
import { SectionCard as Card } from "./SectionCard";
import { State as QueryState, result } from "./request";
import { key } from "./forms";
import { dateValue, safeLink, type Item } from "./model";
import {
  count,
  decisionTone,
  host,
  ideaItem,
  isActive,
  lineAmount,
  missingKinds,
  pct,
  quotaLine,
  rub,
  type MarketReport,
  type MarketRun,
} from "./market-model";

function Source({ url, label }: { url?: string | null; label?: string }) {
  const href = safeLink(url);
  if (!url) return null;
  return href ? (
    <a className="ir23-link" href={href} target="_blank" rel="noreferrer">
      {label ?? host(url)}
      <ExternalLink size={12} aria-hidden="true" />
    </a>
  ) : (
    <span className="muted">{label ?? host(url)}</span>
  );
}

function Progress({ run, onRetry }: { run: MarketRun; onRetry?: () => void }) {
  return (
    <AiProgress
      phase={aiPhase(run.status)}
      since={run.started_at ?? run.created_at}
      label={run.status === "running" ? ir23.running : run.status === "queued" ? ir23.queued : undefined}
      detail={run.status === "failed" ? undefined : ir23.canLeave}
      error={run.error ?? ir23.failed}
      expected={ir23.expected}
      onRetry={onRetry}
    />
  );
}

export function MarketReportView({ run }: { run: MarketRun }) {
  const report = run.report as MarketReport;
  const lines = report.economics?.lines ?? [];
  const totals = report.totals;
  const missing = missingKinds(totals?.complete);
  const shelf = report.shelf_price;
  const notes = report.notes ?? [];
  const pages = report.opened_pages ?? [];
  return (
    <div className="ir23-report" data-ir23-report>
      <section className={`ir23-verdict ir23-${run.decision ?? "check"}`} aria-labelledby={`ir23-verdict-${run.id}`}>
        <div className="row np-wrap ir23-verdict-head">
          <h3 id={`ir23-verdict-${run.id}`}>{ir23.verdictTitle}</h3>
          <Badge tone={decisionTone(run.decision)}>{run.decision === "check" || !run.decision ? ir23.checkSources(run.sources_count) : ir23.verdict[run.decision]}</Badge>
        </div>
        <p>{report.verdict.reason}</p>
        {!!report.verdict.next_steps?.length && (
          <>
            <h4>{ir23.nextSteps}</h4>
            <ol className="ir23-steps">
              {report.verdict.next_steps.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
          </>
        )}
        <p className="muted small">
          {dateValue(run.finished_at ?? run.created_at)} · {ir23.model}: {run.model ?? "—"} · {ir23.sources(run.sources_count)}
        </p>
      </section>
      <p className="ir23-summary">{report.summary}</p>

      <section className="ir23-section" aria-labelledby={`ir23-market-${run.id}`}>
        <h3 id={`ir23-market-${run.id}`}>{ir23.market}</h3>
        <p>{report.market.summary}</p>
        {!!report.market.points?.length && (
          <ul className="ir23-points">
            {report.market.points.map((point, i) => (
              <li key={i}>
                <Badge>{ir23.pointKinds[point.kind] ?? point.kind}</Badge>
                <span>{point.text}</span>
                <Source url={point.source_url} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="ir23-section" aria-labelledby={`ir23-competitors-${run.id}`}>
        <h3 id={`ir23-competitors-${run.id}`}>{ir23.competitors}</h3>
        {report.competitors?.length ? (
          <ul className="ir23-competitors">
            {report.competitors.map((c, i) => (
              <li key={i}>
                <div className="ir23-competitor-name">
                  {safeLink(c.source_url) ? (
                    <a href={safeLink(c.source_url)} target="_blank" rel="noreferrer">
                      {c.name}
                    </a>
                  ) : (
                    <strong>{c.name}</strong>
                  )}
                  <span className="muted small">
                    {[c.brand, ir23.marketplaces[c.marketplace ?? "other"], c.weight].filter(Boolean).join(" · ")}
                  </span>
                </div>
                <dl className="ir23-facts">
                  <div>
                    <dt>{ir23.columns.price}</dt>
                    <dd>{rub(c.price_rub)}</dd>
                  </div>
                  <div>
                    <dt>{ir23.columns.rating}</dt>
                    <dd>{c.rating == null ? "—" : `★ ${c.rating.toLocaleString("ru-RU")}`}</dd>
                  </div>
                  <div>
                    <dt>{ir23.columns.reviews}</dt>
                    <dd>{count(c.reviews)}</dd>
                  </div>
                </dl>
                {c.note && <p className="muted small">{c.note}</p>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{ir23.noCompetitors}</p>
        )}
      </section>

      <section className="ir23-section" aria-labelledby={`ir23-shelf-${run.id}`}>
        <h3 id={`ir23-shelf-${run.id}`}>{ir23.shelf}</h3>
        {shelf ? (
          <>
            <dl className="ir23-facts ir23-facts-wide">
              <div>
                <dt>{ir23.range}</dt>
                <dd>
                  {rub(shelf.low_rub)} – {rub(shelf.high_rub)}
                </dd>
              </div>
              <div>
                <dt>{ir23.typical}</dt>
                <dd>{rub(shelf.typical_rub)}</dd>
              </div>
              {report.recommendation && (
                <div className="ir23-recommended">
                  <dt>{ir23.recommended}</dt>
                  <dd>{rub(report.recommendation.price_rub)}</dd>
                </div>
              )}
            </dl>
            {report.recommendation && <p>{report.recommendation.reason}</p>}
            {shelf.note && <p className="muted small">{shelf.note}</p>}
            <p className="ir23-links">
              {(shelf.source_urls ?? []).map((url) => (
                <Source key={url} url={url} />
              ))}
            </p>
          </>
        ) : (
          <p className="muted">{ir23.noShelf}</p>
        )}
      </section>

      <section className="ir23-section" aria-labelledby={`ir23-economics-${run.id}`}>
        <h3 id={`ir23-economics-${run.id}`}>{ir23.economics}</h3>
        {report.economics_hidden ? (
          <p role="note" className="muted">{ir23.economicsHidden}</p>
        ) : lines.length ? (
          <>
            <ul className="ir23-costs">
              {lines.map((line, i) => (
                <li key={i}>
                  <div className="ir23-cost-head">
                    <span>
                      <strong>{ir23.costKinds[line.kind] ?? line.kind}</strong>
                      <span className="muted"> · {line.label}</span>
                    </span>
                    <span className="ir23-cost-amount">
                      {rub(lineAmount(report, i))}
                      {line.percent_of_price != null && <small className="muted"> ({ir23.ofPrice(pct(line.percent_of_price).replace("\u00a0%", ""))})</small>}
                    </span>
                  </div>
                  <div className="ir23-cost-basis small">
                    {line.basis === "our_data" ? (
                      <span className="ir23-basis ir23-basis-ours">
                        {ir23.ours}
                        {line.source ? `: ${line.source}` : ""}
                      </span>
                    ) : (
                      <span className="ir23-basis">
                        {ir23.marketBasis}
                        {line.source_url && (
                          <>
                            {": "}
                            <Source url={line.source_url} />
                          </>
                        )}
                      </span>
                    )}
                    {line.note && <span className="muted"> · {line.note}</span>}
                  </div>
                </li>
              ))}
            </ul>
            {totals && (
              <dl className="ir23-totals">
                <div>
                  <dt>{ir23.totals.production}</dt>
                  <dd>{rub(totals.production_cost)}</dd>
                </div>
                <div>
                  <dt>{ir23.totals.full}</dt>
                  <dd>{rub(totals.full_cost)}</dd>
                </div>
                <div>
                  <dt>
                    {ir23.totals.price}
                    {totals.price_basis ? ` (${ir23.priceBasis[totals.price_basis]})` : ""}
                  </dt>
                  <dd>{rub(totals.price)}</dd>
                </div>
                <div className={totals.margin_rub != null && totals.margin_rub < 0 ? "ir23-negative" : undefined}>
                  <dt>{ir23.totals.margin}</dt>
                  <dd>
                    {rub(totals.margin_rub)} · {pct(totals.margin_pct)}
                  </dd>
                </div>
                <div>
                  <dt>{ir23.totals.breakEven}</dt>
                  <dd>{rub(totals.break_even_price)}</dd>
                </div>
              </dl>
            )}
            {!!missing.length && <p className="small ir23-warn">{ir23.missingKinds(missing.join(", "))}</p>}
            <p className="muted small">{ir23.computed}</p>
          </>
        ) : (
          <p className="muted">{ir23.noEconomics}</p>
        )}
        {!report.economics_hidden && !!report.economics?.assumptions?.length && (
          <>
            <h4>{ir23.assumptions}</h4>
            <ul>
              {report.economics.assumptions.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="ir23-section" aria-labelledby={`ir23-risks-${run.id}`}>
        <h3 id={`ir23-risks-${run.id}`}>{ir23.risks}</h3>
        <ul className="ir23-points">
          {(report.risks ?? []).map((risk, i) => (
            <li key={i}>
              <Badge tone={risk.kind === "claims" || risk.kind === "certification" || risk.kind === "labeling" ? "info" : "neutral"}>
                {ir23.riskKinds[risk.kind ?? "other"]}
              </Badge>
              <span>{risk.text}</span>
              <Source url={risk.source_url} />
            </li>
          ))}
        </ul>
      </section>

      {!!pages.length && (
        <details className="ir23-details">
          <summary>{ir23.sources(pages.length)}</summary>
          <p className="muted small">{ir23.sourcesHint}</p>
          <ul className="ir23-sources">
            {pages.map((page) => (
              <li key={page.url}>
                <Source url={page.url} label={page.title || host(page.url)} />
                <span className="muted small"> {host(page.url)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {!!notes.length && (
        <details className="ir23-details">
          <summary>{ir23.checks(notes.length)}</summary>
          <ul>
            {notes.map((note, i) => (
              <li key={i} className="small">
                {note}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Idea page: start, progress, the saved report and the history of runs. */
export function IdeaMarketResearch({ ideaId, me }: { ideaId: string; me: Me }) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const query = useQuery({
    queryKey: [...key, "market", ideaId, selected],
    queryFn: () =>
      result(
        api.GET("/v3/new-products/ideas/{identity}/market-research", {
          params: { path: { identity: ideaId }, query: { run: selected ?? undefined } },
        }),
      ),
    refetchInterval: (q) => (q.state.data?.active ? 3000 : false),
  });
  const start = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/ideas/{identity}/market-research", {
          params: { path: { identity: ideaId } },
          body: { request_key: crypto.randomUUID() },
        }),
      ),
    onSuccess: async () => {
      setSelected(null);
      await client.invalidateQueries({ queryKey: [...key, "market"] });
    },
  });
  const data = query.data;
  const active = data?.active ?? null;
  const latest = data?.runs?.[0] ?? null;
  const quota = data?.quota;
  const write = me.permissions.includes("ideas.write");
  const availability = useAIAvailability("idea_market_research", ir23.title, write);
  const canStart = availability.available && !!quota?.available && !active && !start.isPending;
  return (
    <Card
      title={ir23.title}
      aside={
        write ? (
          <Button
            variant="primary"
            icon={<Search size={16} />}
            busy={start.isPending || !!active}
            disabled={!canStart}
            title={quota?.reason ?? undefined}
            onClick={() => start.mutate()}
          >
            {data?.current ? ir23.refresh : ir23.start}
          </Button>
        ) : undefined
      }
    >
      <div className="ir23-card" data-ir23-idea>
        <AIAvailabilityNotice availability={availability} />
        {!data?.current && <p className="muted small">{ir23.hint}</p>}
        {quota && write && <p className={`small ${quota.reason ? "ir23-warn" : "muted"}`}>{quotaLine(quota)}</p>}
        <QueryState pending={query.isPending} error={query.error ?? start.error} retry={() => { start.reset(); void query.refetch(); }} />
        {start.isPending && <AiProgress phase="starting" expected={ir23.expected} />}
        {active && <Progress run={active} />}
        {!active && latest?.status === "failed" && (!data?.current || data.current.id !== latest.id) && (
          <Progress run={latest} onRetry={write && availability.available && quota?.available ? () => start.mutate() : undefined} />
        )}
        {data && !data.runs.length && !active && <p className="muted">{ir23.none}</p>}
        {data?.current?.report && <MarketReportView run={data.current} />}
        {!!data?.runs?.length && (
          <details className="ir23-details">
            <summary>{ir23.history} ({data.runs.length})</summary>
            <ul className="ir23-history">
              {data.runs.map((run) => {
                const shown = data.current?.id === run.id;
                return (
                  <li key={run.id}>
                    <span>
                      <Badge tone={run.status === "failed" ? "danger" : decisionTone(run.decision)}>
                        {run.status === "done" ? ir23.verdict[run.decision ?? "check"] : ir23.status[run.status]}
                      </Badge>{" "}
                      {ir23.historyRow(dateValue(run.finished_at ?? run.created_at), run.sources_count)}
                      {run.model ? ` · ${run.model}` : ""}
                    </span>
                    {run.status === "done" && (
                      <Button size="compact" variant={shown ? "secondary" : "ghost"} disabled={shown} onClick={() => setSelected(run.id)}>
                        {shown ? ir23.shown : ir23.open}
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
          </details>
        )}
      </div>
    </Card>
  );
}

/** «Исследование» tab: pick an idea and start right away; recent research of the team. */
export function MarketResearchPanel({
  me,
  open,
  newIdea,
}: {
  me: Me;
  open: (item: Item) => void;
  newIdea: () => void;
}) {
  const client = useQueryClient();
  const [idea, setIdea] = useState("");
  const [started, setStarted] = useState<string | null>(null);
  const query = useQuery({
    queryKey: [...key, "market", "overview"],
    queryFn: ({ signal }) => result(api.GET("/v3/new-products/market-research", { signal })),
    refetchInterval: (q) => (q.state.data?.recent?.some(isActive) ? 3000 : false),
  });
  const data = query.data;
  const chosen = idea || data?.ideas?.[0]?.id || "";
  const start = useMutation({
    mutationFn: (identity: string) =>
      result(
        api.POST("/v3/new-products/ideas/{identity}/market-research", {
          params: { path: { identity } },
          body: { request_key: crypto.randomUUID() },
        }),
      ),
    onSuccess: async (run) => {
      setStarted(run.id);
      await client.invalidateQueries({ queryKey: [...key, "market"] });
    },
  });
  const write = me.permissions.includes("ideas.write");
  const quota = data?.quota;
  const availability = useAIAvailability("idea_market_research", ir23.title, write);
  const tracked = data?.recent?.find((r) => r.id === started) ?? data?.recent?.find(isActive) ?? null;
  return (
    <section className="card ir23-panel" aria-labelledby="ir23-panel-title" data-ir23-panel>
      <div className="stack ir23-panel-text">
        <h3 id="ir23-panel-title">{ir23.panelTitle}</h3>
        <p className="muted">{ir23.panelHint}</p>
        <AIAvailabilityNotice availability={availability} />
        {quota && write && <p className={`small ${quota.reason ? "ir23-warn" : "muted"}`}>{quotaLine(quota)}</p>}
      </div>
      <QueryState pending={query.isPending} error={query.error ?? start.error} retry={() => { start.reset(); void query.refetch(); }} />
      {data && write && (
        <div className="ir23-start">
          {data.ideas.length ? (
            <Select
              label={ir23.pickIdea}
              value={chosen}
              onChange={setIdea}
              options={data.ideas.map((i) => ({ value: i.id, label: i.title }))}
            />
          ) : (
            <p className="muted">{ir23.noIdeas}</p>
          )}
          <div className="row np-wrap ir23-start-actions">
            {!!data.ideas.length && (
              <Button
                variant="primary"
                icon={<Search size={16} />}
                busy={start.isPending}
                disabled={!chosen || !availability.available || !quota?.available || start.isPending}
                title={quota?.reason ?? undefined}
                onClick={() => start.mutate(chosen)}
              >
                {ir23.start}
              </Button>
            )}
            <Button variant={data.ideas.length ? "secondary" : "primary"} onClick={newIdea}>
              {ir23.newIdea}
            </Button>
          </div>
        </div>
      )}
      {start.isPending && <AiProgress phase="starting" expected={ir23.expected} />}
      {tracked && (isActive(tracked) || tracked.id === started) && (
        <div className="stack ir23-tracked">
          <strong>{tracked.idea_title}</strong>
          {tracked.status === "done" ? (
            <div className="row np-wrap">
              <AiProgress phase="done" label={ir23.done} />
              <Button onClick={() => open(ideaItem(tracked.idea_id, tracked.idea_title))}>{ir23.openReport}</Button>
            </div>
          ) : (
            <Progress run={tracked} />
          )}
        </div>
      )}
      {data && (
        <div className="stack ir23-recent">
          <h4>{ir23.recent}</h4>
          {data.recent.length ? (
            <ul className="ir23-history">
              {data.recent.map((run) => (
                <li key={run.id}>
                  <span className="ir23-recent-title">
                    <strong>{run.idea_title}</strong>
                    <span className="muted small">
                      {dateValue(run.finished_at ?? run.created_at)} · {ir23.sources(run.sources_count)}
                    </span>
                  </span>
                  <span className="row np-wrap">
                    <Badge tone={run.status === "failed" ? "danger" : run.status === "done" ? decisionTone(run.decision) : "info"}>
                      {run.status === "done" ? ir23.verdict[run.decision ?? "check"] : ir23.status[run.status]}
                    </Badge>
                    <Button size="compact" onClick={() => open(ideaItem(run.idea_id, run.idea_title))}>
                      {ir23.openReport}
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{ir23.noRecent}</p>
          )}
        </div>
      )}
    </section>
  );
}
