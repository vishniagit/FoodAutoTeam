import { SectionCard as Card } from "./SectionCard";
import { u22 } from "../../i18n/u22";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import {
  Button,
  EmptyState,
  Input,
  Select,
  Sparkline,
  MarketplaceTag,
} from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { p22 } from "../../i18n/p22";
import { Value, State, numeric } from "../../ui/Operations";
import { FilterBar } from "../../ui/FilterBar";
import { n11 as t } from "../../i18n/n11";
import { result } from "./request";
import { key } from "./forms";
import { rows, record, str, dateValue, type Item } from "./model";
import { filterResearch, initialFilters } from "./research-model";
import Competitors from "./ResearchCompetitors";
export default function ResearchOverview({
  me,
  open,
  start,
  showSearch,
}: {
  me: Me;
  open: (item: Item) => void;
  start: (category?: string) => void;
  showSearch: (id: string) => void;
}) {
  const [offset, setOffset] = useState(0),
    [filters, setFilters] = useState(initialFilters);
  const query = useQuery({
    queryKey: [...key, "research-overview", offset],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/new-products/research", {
          signal,
          params: { query: { offset, limit: 50 } },
        }),
      ),
    staleTime: 60000,
  });
  const data = query.data;
  const categories = [
    ...new Set(
      [...(data?.assortments ?? []), ...(data?.competitors ?? [])]
        .map((r) => str(r.category, ""))
        .filter(Boolean),
    ),
  ].sort((a, b) => a.localeCompare(b, "ru"));
  const assortment = filterResearch(data?.assortments ?? [], filters),
    competitors = filterResearch(data?.competitors ?? [], filters);
  const candidates = filterResearch(data?.candidates ?? [], filters);
  return (
    <div className="stack dashboard-gap">
      <State query={query} />
      {data && (
        <>
          <FilterBar
            count={
              Number(!!filters.q) +
              Number(filters.category !== "all") +
              Number(filters.provider !== "all")
            }
            search={
              <Input
                label={t.search}
                value={filters.q}
                onChange={(e) => setFilters({ ...filters, q: e.target.value })}
              />
            }
          >
            <Select
              label={t.category}
              value={filters.category}
              onChange={(category) => setFilters({ ...filters, category })}
              options={[
                { value: "all", label: t.all },
                ...categories.map((value) => ({ value, label: value })),
              ]}
            />
            <Select
              label={t.provider}
              value={filters.provider}
              onChange={(provider) => setFilters({ ...filters, provider })}
              options={[
                { value: "all", label: t.all },
                ...Object.entries({
                  wb: "Wildberries",
                  ozon: "Ozon",
                  ym: "Яндекс Маркет",
                }).map(([value, label]) => ({ value, label })),
              ]}
            />
            <Select
              label={t.sort}
              value={filters.sort}
              onChange={(sort) => setFilters({ ...filters, sort })}
              options={["title", "priceUp", "priceDown", "newest"].map(
                (value) => ({
                  value,
                  label:
                    t[value as "title" | "priceUp" | "priceDown" | "newest"],
                }),
              )}
            />
          </FilterBar>
          {!(data.assortments ?? []).length &&
          !data.candidates.length &&
          !data.competitors.length &&
          !data.searches.length &&
          !data.radar.length ? (
            <EmptyState
              title={u22.research.emptyTitle}
              reason={`${u22.research.emptyReason} ${u22.research.example}`}
              action={
                me.permissions.includes("ideas.write") ? (
                  <Button variant="primary" onClick={() => start()}>{u22.research.startFirst}</Button>
                ) : undefined
              }
            />
          ) : (
            <>
              {!assortment.length &&
                !competitors.length &&
                !candidates.length &&
                (filters.q ||
                  filters.category !== "all" ||
                  filters.provider !== "all") && (
                  <EmptyState
                    title={t.filtersEmpty}
                    reason={t.noMatches}
                    action={
                      <Button onClick={() => setFilters(initialFilters)}>
                        {t.reset}
                      </Button>
                    }
                  />
                )}
              {!!assortment.length && (
                <section className="stack">
                  <h3>{t.niches}</h3>
                  <div className="n11-cards">
                    {assortment.map((r) => (
                      <Card key={str(r.category)} title={str(r.category)}>
                        <p className="muted">{str(r.source)}</p>
                        <dl className="n11-metrics">
                          <div>
                            <dt>{t.products}</dt>
                            <dd>
                              <Value value={r.count} />
                            </dd>
                          </div>
                          <div>
                            <dt>{t.price}</dt>
                            <dd>
                              <Value value={r.price_min} currency /> –{" "}
                              <Value value={r.price_max} currency />
                            </dd>
                          </div>
                          <div>
                            <dt>{t.sales}</dt>
                            <dd>
                              <Value value={null} reason={t.absent} />
                            </dd>
                          </div>
                        </dl>
                        <Button onClick={() => start(str(r.category))}>
                          {t.start}
                        </Button>
                      </Card>
                    ))}
                  </div>
                </section>
              )}
              {me.permissions.includes("sales.read") && (
                <Competitors me={me} watches={competitors} />
              )}
              <Card title={t.evidence}>
                {candidates.length ? (
                  <DataTable defaultVisible={ids => ids.slice(0, 6)} tableId="new-products.research-overview.1"
                    caption={t.evidence}
                    data={candidates}
                    columns={[
                      {
                        accessorKey: "name",
                        header: t.sourceName,
                        cell: ({ row }) => (
                          <button
                            className="np-name"
                            onClick={() =>
                              showSearch(str(row.original.search_id))
                            }
                          >
                            {str(row.original.name)}
                          </button>
                        ),
                      },
                      {
                        accessorKey: "status",
                        header: t.status,
                        cell: ({ row }) =>
                          p22.states[str(row.original.status)] ??
                          str(row.original.status),
                      },
                      { accessorKey: "summary", header: t.excerpt },
                    ]}
                    onOpen={(c) => showSearch(str(c.search_id))}
                  />
                ) : (
                  <p className="muted">{t.noCandidatesReason}</p>
                )}
              </Card>
              <Card title={t.radar}>
                {competitors.filter(
                  (r) =>
                    numeric(r.price_change) !== null &&
                    numeric(r.price_change) !== 0,
                ).length ? (
                  competitors
                    .filter(
                      (r) =>
                        numeric(r.price_change) !== null &&
                        numeric(r.price_change) !== 0,
                    )
                    .map((r) => (
                      <div className="n11-radar" key={str(r.id)}>
                        <div>
                          <strong>{str(r.seller)}</strong>
                          <p className="muted">
                            {dateValue(record(r.latest).observed_at)}
                          </p>
                        </div>
                        <MarketplaceTag
                          market={r.provider as "wb" | "ozon" | "ym"}
                        />
                        <span className="n11-number">
                          <Value value={r.price_change} currency />
                        </span>
                        <Sparkline
                          id={`research.radar.${str(r.id)}`}
                          label={t.priceHistory}
                          values={rows(r.history).map((h) => numeric(h.price))}
                          labels={rows(r.history).map((h) =>
                            str(h.observed_at),
                          )}
                          aggregation="last"
                          compact
                        />
                      </div>
                    ))
                ) : (
                  <EmptyState title={t.noRadar} reason={t.noRadarReason} />
                )}
              </Card>
              {!!data.radar.length && (
                <Card title={t.ideaScores}>
                  {data.radar.map((r) => (
                    <div className="n11-radar" key={str(r.id)}>
                      <strong>{str(r.title)}</strong>
                      <span className="n11-number">
                        {t.score}: <Value value={r.score} />
                      </span>
                      <Button
                        onClick={() =>
                          open({
                            id: str(r.id),
                            kind: "idea",
                            title: str(r.title),
                            stage: str(r.status),
                            version: Number(r.idea_version),
                            updated_at: "",
                          })
                        }
                      >
                        {t.ai}
                      </Button>
                    </div>
                  ))}
                </Card>
              )}
            </>
          )}
          {(offset > 0 || data.has_more) && (
          <Card title={t.batch}>
          <div className="row np-wrap">
            <Button
              aria-label={t.previous}
              disabled={!offset}
              onClick={() => setOffset(Math.max(0, offset - 50))}
            >
              ←
            </Button>
            <span className="muted">
              {t.batch} {offset / 50 + 1}
            </span>
            <Button
              aria-label={t.next}
              disabled={!data.has_more}
              onClick={() => setOffset(offset + 50)}
            >
              →
            </Button>
          </div>
          </Card>
          )}
        </>
      )}
    </div>
  );
}
