import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { MarketplaceTag } from "../../ui/primitives";
import { useEffect, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { DataTable } from "../../ui/data";
import { date } from "../../lib/format";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { TableActions } from "../../ui/OverflowMenu";
import PeriodPicker, { periodLabel } from "../../ui/PeriodPicker";
import { Data, response, useAction } from "../tables/shared";
import { record, text } from "../finance/model";
import { ExportButton } from "../reports/ExportPrint";
import { Draft } from "./Prices";
import Focus from "./Focus";
import { type Filters } from "./model";
import { p17 as t } from "./p17-copy";
import { sales } from "./copy";
import { money, number } from "./p17-model";
type Observation = components["schemas"]["Signals"]["items"][number];
type Decision = components["schemas"]["SalesDecision"];
type Create =
  components["schemas"]["apps__api__services__sales_decisions__CreateInput"];
const key = ["platform", "sales", "signals"];
const today = () => new Date().toISOString().slice(0, 10);
export default function Signals({ filters, me,
  onDefaultPeriod,
}: { filters: Filters; me: Me; onDefaultPeriod?: (period: string) => void;
}) {
  const drill = useDrillDown();
  const [edit, setEdit] = useState<Observation | null>(null),
    [draftOffer, setDraftOffer] = useState("");
  const query = useQuery({
    queryKey: [...key, filters.period, filters.provider],
    queryFn: () =>
      response(api.GET("/v3/sales/signals", { params: { query: filters } })),
    staleTime: 60_000,
  });
  const decisions = useInfiniteQuery({
    queryKey: [...key, "decisions"],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      response(
        api.GET("/v3/sales/decisions", {
          params: { query: { offset: pageParam } },
        }),
      ),
    getNextPageParam: (page, pages) =>
      page.has_more ? pages.length * 25 : undefined,
  });
  const prices = useQuery({
    queryKey: ["platform", "sales", "prices", filters],
    queryFn: () =>
      response(api.GET("/v3/sales/prices", { params: { query: filters } })),
    enabled: !!draftOffer && me.permissions.includes("mp_actions.write"),
    staleTime: 60_000,
  });
  const weekly = record(query.data?.weekly);
  const since = text(record(weekly.period).since, ""), until = text(record(weekly.period).until, "");
  useEffect(() => {
    if (
      onDefaultPeriod && /^\d{4}-\d{2}-\d{2}$/.test(since) &&
      /^\d{4}-\d{2}-\d{2}$/.test(until)
    )
      onDefaultPeriod(`${since}:${until}`);
  }, [since, until, onDefaultPeriod]);
  const draft = draftOffer
    ? prices.data?.items.find((p) => p.offer_id === draftOffer)
    : undefined;
  return (
    <ScreenLayout page="sales:signals" className="stack">
      <ExportButton
        run={() =>
          response(
            api.POST("/v3/sales/export", {
              body: {
                ...filters,
                q: "",
                sort: "source",
                breakdown: "sku",
                tab: "signals",
              },
            }),
          )
        }
      />
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data && (
        <>
          <Focus />
          <ScreenBlock
            id="details"
            title={blockTitle(t.weekly, layoutCopy.details)}
          >
            <Card title={t.weekly}>
            <p className="muted">
              {t.weeklySource}: {date(text(record(weekly.period).since, ""))}{" "}
                — {date(text(record(weekly.period).until, ""))}
            </p>
            {Object.entries(t.weeklyKinds).map(([kind, title]) => {
              const rows = Array.isArray(weekly[kind])
                ? (weekly[kind] as unknown[])
                : [];
              return (
                <details
                  className="p17-weekly"
                  key={kind}
                  open={kind === "drops"}
                >
                  <summary>
                    {title} · {rows.length}
                  </summary>
                  {rows.length > 0 && (
                    <Data tableId={`sales.signals.${kind}`}
                      caption={title}
                      headings={[t.name, t.before, t.after, t.note]}
                    >
                      {rows.map((raw, i) => {
                        const r = record(raw);
                        return (
                          <tr key={i}>
                            <th scope="row">
                                {typeof (r.sku_id ?? r.id) === "string" ? (
                                  <DrillLink href={`/products/${encodeURIComponent(String(r.sku_id ?? r.id))}`}
                                    title={text(r.name)}
                                  />
                                ) : (
                                  text(r.name)
                                )}
                              </th>
                              <td>{number(r.before)}</td>
                            <td>{number(r.after ?? r.available)}</td>
                            <td>
                              {Array.isArray(r.causes)
                                ? r.causes.map(String).join(" · ")
                                : text(r.top_region, "—")}
                            </td>
                          </tr>
                        );
                      })}
                    </Data>
                  )}
                </details>
              );
            })}
          </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-1"
            title={blockTitle(
              `${t.observation} · ${periodLabel(filters.period)}`,
              layoutCopy.details,
            )}
          >
            <Card title={`${t.observation} · ${periodLabel(filters.period)}`}>
            <div className="p17-grid p17-observations-grid">
              {query.data.items.length === 0 && (
                <EmptyState reason={t.noRows} />
              )}
              <DataTable
                  defaultVisible={(ids) => ids.slice(0, 6)} tableId="sales.decisions"
                caption={t.observation}
                data={query.data.items}
                virtual
                columns={[
                  { accessorKey: "name", header: t.name, meta: { kind: "longtext" }, cell: ({ row }) => (
                        <DrillLink href={`/products/${encodeURIComponent(String(row.original.sku_id ?? row.original.id))}`}
                          title={row.original.name}
                        />
                      ),
                    },
                  {
                    accessorKey: "provider",
                    header: t.sku,
                    meta: { kind: "code" },
                    cell: ({ row: { original: r } }) => (
                        <span>
                          <MarketplaceTag market={r.provider} /> ·{" "}
                          {r.external_sku}
                        </span>
                      ),
                    },
                  {
                    id: "revenue",
                    header: t.netShort,
                    meta: { kind: "money" },
                    cell: ({ row: { original: r } }) => (
                      <span title={r.gaps.join(" · ")}>
                        {r.observation.sales_complete
                          ? money(r.observation.net_revenue)
                          : "—"}
                      </span>
                    ),
                  },
                  {
                    id: "units",
                    header: t.unitsShort,
                    meta: { kind: "number" },
                    cell: ({ row: { original: r } }) =>
                      r.observation.sales_complete
                        ? number(r.observation.net_units)
                        : "—",
                  },
                  {
                    id: "suggestion",
                    header: t.kind,
                    meta: { kind: "longtext" },
                    cell: ({ row: { original: r } }) => (
                      <span title={r.gaps.join(" · ")}>
                        {r.suggestions.map((s) => s.reason).join(" · ") ||
                          r.gaps.join(" · ") ||
                          t.noSuggestions}
                      </span>
                    ),
                  },
                  {
                    id: "action",
                    header: t.actions,
                    enableSorting: false,
                    meta: { kind: "actions", actions: true },
                    // H18: one compact primary action, the rest in «⋯».
                    cell: ({ row: { original: item } }) => (
                      <TableActions
                        label={`${t.moreActions}: ${item.name}`}
                        primary={
                          <Button
                            size="compact"
                            disabled={!item.can_create}
                            title={`${t.accept} / ${t.task}`}
                            aria-label={`${t.accept} / ${t.task}: ${item.name}`}
                            onClick={() => setEdit(item)}
                          >
                            {t.accept}
                          </Button>
                        }
                        more={[
                          ...(me.permissions.includes("mp_actions.write")
                            ? [
                                {
                                  id: "price",
                                  label: t.draft,
                                  run: () => setDraftOffer(item.offer_id),
                                },
                              ]
                            : []),
                          ...(item.sku_id
                            ? [
                                {
                                  id: "product",
                                  label: t.openProduct,
                                  run: () =>
                                    drill(
                                      `/products/${encodeURIComponent(item.sku_id!)}`,
                                    ),
                                },
                              ]
                            : []),
                        ]}
                      />
                    ),
                  },
                ]}
              />
            </div>
          </Card>
          </ScreenBlock>
        </>
      )}
      <ScreenBlock
        id="details-2"
        title={blockTitle(t.decisions, layoutCopy.details)}
      >
        <Card title={t.decisions}>
        <QueryState
          pending={decisions.isPending}
          error={decisions.error}
          retry={() => void decisions.refetch()}
        />
        {decisions.data?.pages
          .flatMap((p) => p.items)
          .map((d) => (
            <DecisionItem key={d.id} value={d} />
          ))}
        {decisions.hasNextPage && (
          <Button
            disabled={decisions.isFetchingNextPage}
            onClick={() => void decisions.fetchNextPage()}
          >
            {t.more}
          </Button>
        )}
      </Card>
      </ScreenBlock>
      {edit && query.data && (
        <CreateDecision
          item={edit}
          since={query.data.since}
          until={query.data.until}
          close={() => setEdit(null)}
        />
      )}
      {draftOffer && !draft?.action_context && (
        <Dialog
          open
          title={t.draft}
          description={sales.draftDescription}
          onOpenChange={(open) => !open && setDraftOffer("")}
        >
          <QueryState
            pending={prices.isPending}
            error={prices.error}
            retry={() => void prices.refetch()}
          />
          {prices.data && <EmptyState reason={sales.noContext} />}
        </Dialog>
      )}
      {draft?.action_context && (
        <Draft
          edit={{ row: draft, kind: "price" }}
          close={() => setDraftOffer("")}
          done={() => setDraftOffer("")}
        />
      )}
    </ScreenLayout>
  );
}
function CreateDecision({
  item,
  since,
  until,
  close,
}: {
  item: Observation;
  since: string;
  until: string;
  close: () => void;
}) {
  const [kind, setKind] = useState<Create["kind"]>(
      item.suggestions[0]?.kind ?? "price",
    ),
    [note, setNote] = useState(item.suggestions[0]?.reason ?? ""),
    [due, setDue] = useState(today()),
    [requestKey] = useState(() => crypto.randomUUID());
  const action = useAction(key);
  const save = (reject = false) =>
    action.run(
      () =>
        response(
          api.POST(
            reject ? "/v3/sales/decisions/reject" : "/v3/sales/decisions",
            {
              body: {
                request_key: requestKey,
                offer_id: item.offer_id,
                kind,
                since,
                until,
                source_hash: item.source_hash,
                note,
                due_on: due,
                expected_profit_delta: null,
              },
            },
          ),
        ),
      close,
    );
  return (
    <Dialog
      open
      title={t.kind}
      description={item.name}
      onOpenChange={(open) => !open && close()}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <p className="muted small">{t.acceptCreatesTask}</p>
        <Select
          label={t.kind}
          value={kind}
          onChange={(v) => setKind(v as Create["kind"])}
          options={[...t.kinds]}
        />
        <Input
          label={t.note}
          value={note}
          minLength={3}
          maxLength={2000}
          required
          onChange={(e) => setNote(e.target.value)}
        />
        <PeriodPicker
          mode="date"
          label={t.due}
          value={due}
          onChange={setDue}
          min={today()}
          required
        />
        {action.error && <p role="alert">{action.error}</p>}
        <Button
          type="button"
          disabled={action.busy || note.trim().length < 3}
          onClick={() => void save(true)}
        >
          {t.reject}
        </Button>
        <Button
          variant="primary"
          type="submit"
          disabled={action.busy || note.trim().length < 3}
        >
          {t.accept} / {t.task}
        </Button>
      </form>
    </Dialog>
  );
}
function DecisionItem({ value }: { value: Decision }) {
  const [expanded, setExpanded] = useState(false),
    [note, setNote] = useState(""),
    [reference, setReference] = useState(""),
    [day, setDay] = useState(today());
  const action = useAction(key);
  const detail = useQuery({
    queryKey: [...key, "decision", value.id, value.revision],
    queryFn: () =>
      response(
        api.GET("/v3/sales/decisions/{identity}", {
          params: { path: { identity: value.id } },
        }),
      ),
    enabled: expanded,
  });
  const assessment = record(detail.data?.assessment ?? detail.data?.result);
  const send = (operation: "cancel" | "implemented" | "evaluate") =>
    void action.run(() =>
      response(
        api.POST("/v3/sales/decisions/{identity}/events", {
          params: { path: { identity: value.id } },
          body: {
            request_key: crypto.randomUUID(),
            revision: value.revision,
            action: operation,
            note,
            source_ref: reference,
            implemented_on: operation === "implemented" ? day : null,
            preview_hash:
              operation === "evaluate" ? text(assessment.preview_hash) : null,
          },
        }),
      ),
    );
  return (
    <article className="stack p17-observation" data-decision-id={value.id}>
      <Toolbar>
        <Button onClick={() => setExpanded(!expanded)}>{value.name}</Button>
        <Badge>{t.decisionStatuses[value.status] ?? value.status}</Badge>
        <a href={`/tasks/${value.task_id}`}>{t.openTask}</a>
      </Toolbar>
      <p>{value.note}</p>
      {expanded && (
        <>
          <QueryState
            pending={detail.isPending}
            error={detail.error}
            retry={() => void detail.refetch()}
          />
          <ol>
            {value.history.map((event, i) => (
              <li key={i}>
                {t.decisionStatuses[text(event.status)] ?? text(event.status)} ·{" "}
                {text(event.note)}
              </li>
            ))}
          </ol>
          {value.can_write &&
            !["cancelled", "evaluated"].includes(value.status) && (
              <>
                <Input
                  label={t.note}
                  value={note}
                  minLength={3}
                  maxLength={2000}
                  onChange={(e) => setNote(e.target.value)}
                />
                <Input
                  label={t.reference}
                  value={reference}
                  minLength={3}
                  maxLength={1000}
                  onChange={(e) => setReference(e.target.value)}
                />
                <PeriodPicker
                  mode="date"
                  label={t.implementedOn}
                  value={day}
                  onChange={setDay}
                  max={today()}
                />
                <Toolbar>
                  <Button
                    disabled={
                      action.busy ||
                      note.trim().length < 3 ||
                      reference.trim().length < 3
                    }
                    onClick={() => send("cancel")}
                  >
                    {t.reject}
                  </Button>
                  {value.status === "proposed" && (
                    <Button
                      disabled={
                        action.busy ||
                        note.trim().length < 3 ||
                        reference.trim().length < 3
                      }
                      onClick={() => send("implemented")}
                    >
                      {t.implemented}
                    </Button>
                  )}
                  {value.status === "implemented" && (
                    <Button
                      disabled={
                        action.busy ||
                        !assessment.ready ||
                        note.trim().length < 3 ||
                        reference.trim().length < 3
                      }
                      onClick={() => send("evaluate")}
                    >
                      {t.evaluate}
                    </Button>
                  )}
                </Toolbar>
                {assessment.reason && <p>{text(assessment.reason)}</p>}
              </>
            )}
          {assessment.ready && (
            <>
              <p>{t.observed}</p>
              <Data tableId="sales.signals.2"
                caption={t.evaluate}
                headings={[t.name, t.beforeResult, t.afterResult, t.delta]}
              >
                {Object.entries(record(assessment.delta))
                  .filter(([k]) => k !== "financial")
                  .map(([k, v]) => (
                    <tr key={k}>
                      <th scope="row">{t.metricNames[k] ?? k}</th>
                      <td>{number(record(assessment.before)[k])}</td>
                      <td>
                        {number(
                          record(record(assessment.after).observation)[k],
                        )}
                      </td>
                      <td>{number(v)}</td>
                    </tr>
                  ))}
              </Data>
            </>
          )}
          {action.error && <p role="alert">{action.error}</p>}
        </>
      )}
    </article>
  );
}
