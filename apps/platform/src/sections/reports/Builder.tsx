import { effectiveRoles } from "../../shell/model";
import AskData from "../ai-data/AskData";
import { answerDraft, readAnswer, viewerKey } from "../ai-data/model";
import Select from "./ReportSelect";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowUp, ArrowDown, GripVertical } from "lucide-react";
import { api } from "../../api/client";
import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import type { Me } from "../../shell/model";
import { Button, Card, Checkbox, Input, EmptyState } from "../../ui/primitives";
import { Tabs } from "../../ui/overlays";
import { tableKey } from "../tables/model";
import { response, State, useAction, Failure } from "../tables/shared";
import { r } from "./copy";
import { u } from "./ui-copy";
import {
  canEdit,
  defaultQuery,
  reportKey,
  type Query,
  type Kind,
  type Document,
} from "./model";
import { periodSummary, resolvePeriod, validPeriod } from "./period-model";
import { stepSummary } from "./builder-model";
import PeriodControl from "./PeriodControl";
import MetricPicker from "./MetricPicker";
import ReportResult from "./ReportResult";
import { SourceFreshness } from "../../explain/SourceFreshness";
import Automation from "./Automation";
import Filters from "./Filters";
import AddToDashboard from "./AddToDashboard";
import { ExportButton, PrintArea, PrintButton } from "./ExportPrint";
import { readChartTransfer } from "../../ui/ChartTransfer";
import { starterReports, starterQuery } from "./starters";
import { chartData } from "./model";
import { recommendedChartView } from "../../ui/chart-layout";
import { charts as chartCopy } from "../../i18n/charts";

export default function Builder({
  me,
  id,
  open,
  go,
}: {
  me: Me;
  id?: string;
  open: (doc: { id: string; name: string }) => void;
  go: (path: string) => void;
}) {
  const doc = useQuery({
    queryKey: [...reportKey, id, "document"],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}", {
          params: { path: { identity: id! } },
        }),
      ),
    enabled: !!id,
    staleTime: 30_000,
  });
  if (id && !doc.data) return <State query={doc} />;
  return (
    <Editor key={id ?? "new"} me={me} document={doc.data} open={open} go={go} />
  );
}
function Editor({
  me,
  document,
  open,
  go,
}: {
  me: Me;
  document?: Document;
  open: (doc: { id: string; name: string }) => void;
  go: (path: string) => void;
}) {
  const [aiDraft] = useState(() =>
    document ? null : readAnswer(viewerKey(me)),
  );
  const [transfer] = useState(() =>
    document ? null : readChartTransfer(`${me.tenant_id}:${me.id}`),
  );
  const template = new URLSearchParams(location.search).get("template");
  const [draft, setDraft] = useState<Query>(() => {
    const initial = document?.query ??
      aiDraft?.query ??
      transfer?.query ??
      starterQuery(template) ?? {
        ...defaultQuery,
        metrics: [],
        dimensions: [],
      };
    return { ...initial, period: resolvePeriod(initial.period) };
  });
  const [name, setName] = useState(
    document?.name ??
      aiDraft?.name ??
      transfer?.label ??
      starterReports.find((item) => item.id === template)?.label ??
      r.new,
  );
  const [kind, setKind] = useState<Kind | "auto">(
    (document?.kind as Kind) ??
      aiDraft?.kind ??
      (transfer
        ? (
            {
              line: "line",
              area: "line",
              bar: "bar",
              stacked: "bar",
              percent: "bar",
              waterfall: "waterfall",
              table: "table",
            } as const
          )[transfer.settings.view]
        : "auto"),
  );
  const [access, setAccess] = useState(
    document?.acl.read?.length ? "team" : "private",
  );
  const [revision, setRevision] = useState(document?.version);
  const [conflict, setConflict] = useState(false);
  const [add, setAdd] = useState(false);
  const [scheduleSignal, setScheduleSignal] = useState(0);
  const [dimensionDrag, setDimensionDrag] = useState<string | null>(null);
  const tables = useQuery({
    queryKey: [...tableKey, "list"],
    queryFn: () => response(api.GET("/v3/tables")),
    staleTime: 30_000,
  });
  const marketplaceSources = useQuery({
    queryKey: [...reportKey, "marketplaces", me.tenant_id],
    enabled: me.permissions.includes("marketplace_reports.read"),
    staleTime: Infinity,
    queryFn: () => response(api.GET("/v3/reports/marketplace-analytics/sources")),
  });
  const catalog = useQuery({
    queryKey: [...reportKey, "catalog", draft.source],
    queryFn: () =>
      response(
        api.GET("/v3/reports/catalog", {
          params: { query: { source: draft.source } },
        }),
      ),
    staleTime: 30_000,
  });
  const ai = !!draft.source?.startsWith("ai_table:");
  const sourceTable = useQuery({
    queryKey: [...tableKey, draft.source, "report-columns"],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: draft.source!.slice(9) } },
        }),
      ),
    enabled: ai,
  });
  const effective: Query = {
    ...draft,
    period: resolvePeriod(draft.period),
    metrics: draft.metrics.filter((key) =>
      catalog.data?.metrics.some((m) => m.key === key),
    ),
    dimensions: draft.dimensions?.filter((key) =>
      catalog.data?.dimensions.some(
        (d) => d.key === key && d.available !== false,
      ),
    ),
  };
  const valid = validPeriod(effective.period) && effective.metrics.length > 0;
  const query = useQuery({
    queryKey: [...reportKey, "query", effective],
    queryFn: () => response(api.POST("/v3/reports/query", { body: effective })),
    enabled: !!catalog.data && valid,
    staleTime: 30_000,
  });
  const action = useAction(reportKey);
  const autoMetric = effective.metrics[0];
  const autoData = query.data ? chartData(query.data, autoMetric) : undefined;
  const autoView = autoData
    ? recommendedChartView({
        labels: autoData.labels,
        dates: autoData.dates,
        series: autoData.series ?? [
          { id: "total", label: autoMetric, values: autoData.values },
        ],
        unit:
          catalog.data?.metrics.find((m) => m.key === autoMetric)?.unit ?? "",
        aggregation: catalog.data?.metrics
          .find((m) => m.key === autoMetric)
          ?.formula.startsWith("SUM(")
          ? "sum"
          : "none",
      })
    : "table";
  const selectedKind: Kind =
    kind === "auto"
      ? autoView === "percent"
        ? "bar"
        : (autoView as Kind)
      : kind;
  const gridView =
    selectedKind === "pivot" && (effective.dimensions?.length ?? 0) >= 2
      ? "pivot"
      : selectedKind === "table" || selectedKind === "pivot"
        ? "table"
        : undefined;
  const writable = document
    ? canEdit(document, me)
    : me.permissions.includes("reports.write");
  const owner =
    !document || document.owner === me.id || effectiveRoles(me).includes("admin");
  const dirty =
    !!document &&
    (name !== document.name ||
      selectedKind !== document.kind ||
      JSON.stringify(effective) !== JSON.stringify(document.query) ||
      access !== (document.acl.read?.length ? "team" : "private"));
  const change = (patch: Partial<Query>) =>
    setDraft((old) => ({ ...old, ...patch }));
  const summaries = stepSummary(effective, catalog.data, selectedKind);
  const dimensions = effective.dimensions ?? [];
  function moveDimension(key: string, target: number) {
    const next = dimensions.filter((value) => value !== key);
    next.splice(Math.max(0, target), 0, key);
    change({ dimensions: next });
  }
  function save() {
    const body = {
      name,
      query: effective,
      kind: selectedKind,
      acl: owner
        ? access === "team"
          ? {
              read: ["head", "marketplace_manager", "designer"],
              write: ["head"],
            }
          : { read: [], write: [] }
        : document!.acl,
    };
    void action.run(
      async () => {
        try {
          return await (document
            ? response(
                api.PUT("/v3/reports/{identity}", {
                  params: { path: { identity: document.id } },
                  body: { ...body, version: revision! },
                }),
              )
            : response(api.POST("/v3/reports", { body })));
        } catch (error) {
          if (error instanceof Failure && error.status === 409)
            setConflict(true);
          throw error;
        }
      },
      (saved) => {
        setRevision(saved.version);
        open(saved);
      },
    );
  }
  const examples = (
    <div className="r3-examples">
      {starterReports.map((starter) => (
        <Button
          key={starter.id}
          onClick={() => {
            setDraft(starterQuery(starter.id)!);
            setName(starter.label);
            setKind(starter.id === "daily" ? "line" : "table");
          }}
        >
          {starter.label}
        </Button>
      ))}
    </div>
  );

  return (
    <>
      <AskData
        me={me}
        apply={(answer) => {
          const value = answerDraft(answer);
          if (value) {
            setDraft({
              ...value.query,
              period: resolvePeriod(value.query.period),
            });
            setName(value.name);
            setKind(value.kind);
          }
        }}
      />
      <div className="report-layout r3-builder">
        <aside className="stack" aria-label={r.settings}>
          {u.steps.map((title, index) => (
            <details className="card r3-step" key={title} open>
              <summary>
                <strong>
                  {index + 1}. {title}
                </strong>
                <span className="small muted">{summaries[index]}</span>
              </summary>
              <div className="stack">
                {index === 0 && (
                  <>
                    <Select
                      label={r.source}
                      value={draft.source ?? "system"}
                      onChange={(source) =>
                        change({
                          source,
                          metrics: [],
                          dimensions: [],
                          filters: {},
                          date_column: null,
                          compare: null,
                          sort: [],
                        })
                      }
                      options={[
                        { value: "system", label: r.system },
                        ...(marketplaceSources.data?.items ?? []).map((source) => ({ value: source.key, label: source.label })),
                        ...(tables.data?.items ?? [])
                          .filter((t) => t.source_kind === "user")
                          .map((t) => ({
                            value: `ai_table:${t.id}`,
                            label: t.name,
                          })),
                      ]}
                    />
                    <State query={catalog} />
                    {catalog.data && (
                      <MetricPicker
                        catalog={catalog.data}
                        value={effective.metrics}
                        onChange={(metrics) => change({ metrics })}
                      />
                    )}
                    {catalog.data?.metrics.length === 0 && <p>{r.noMetrics}</p>}
                  </>
                )}
                {index === 1 && (
                  <>
                    <fieldset className="r3-dimensions stack">
                      <legend>{r.dimensions}</legend>
                      {kind === "pivot" && (
                        <p className="small muted">{u.dimensionLimit}</p>
                      )}
                      <div className="r3-dimension-options">
                        {catalog.data?.dimensions
                          .filter((d) => d.available !== false)
                          .map((d) => (
                            <label
                              className="r3-option"
                              key={d.key}
                              title={d.description}
                            >
                              <Checkbox
                                label={d.name}
                                checked={dimensions.includes(d.key)}
                                onChange={(checked) => {
                                  if (!checked)
                                    change({
                                      dimensions: dimensions.filter(
                                        (key) => key !== d.key,
                                      ),
                                    });
                                  else if (
                                    dimensions.length <
                                    (kind === "pivot" ? 2 : 8)
                                  )
                                    change({
                                      dimensions: [...dimensions, d.key],
                                    });
                                }}
                              />
                              <span>{d.name}</span>
                            </label>
                          ))}
                      </div>
                      <ol className="r3-dimension-order">
                        {dimensions.map((key, i) => (
                          <li
                            key={key}
                            onDragOver={(e) => e.preventDefault()}
                            onDrop={(e) => {
                              e.preventDefault();
                              if (dimensionDrag)
                                moveDimension(dimensionDrag, i);
                              setDimensionDrag(null);
                            }}
                          >
                            <Button
                              draggable
                              variant="ghost"
                              aria-label={`${u.move}: ${catalog.data?.dimensions.find((d) => d.key === key)?.name ?? key}`}
                              onDragStart={() => setDimensionDrag(key)}
                              onDragEnd={() => setDimensionDrag(null)}
                            >
                              <GripVertical size={14} />
                              {catalog.data?.dimensions.find(
                                (d) => d.key === key,
                              )?.name ?? key}
                            </Button>
                            <Button
                              size="icon"
                              aria-label={`${u.up}: ${key}`}
                              disabled={i === 0}
                              onClick={() => moveDimension(key, i - 1)}
                            >
                              <ArrowUp size={14} />
                            </Button>
                            <Button
                              size="icon"
                              aria-label={`${u.down}: ${key}`}
                              disabled={i === dimensions.length - 1}
                              onClick={() => moveDimension(key, i + 1)}
                            >
                              <ArrowDown size={14} />
                            </Button>
                          </li>
                        ))}
                      </ol>
                    </fieldset>
                    <Filters
                      query={effective}
                      catalog={catalog.data}
                      owner={`${me.tenant_id}:${me.id}`}
                      change={change}
                    />
                    <PeriodControl
                      label={r.period}
                      value={draft.period}
                      dashboard
                      onChange={(value) => {
                        if (value) change({ period: value });
                      }}
                    />
                    {ai && (
                      <>
                        <State query={sourceTable} />
                        <Select
                          label={r.dateColumn}
                          value={draft.date_column ?? "none"}
                          onChange={(value) =>
                            change({
                              date_column: value === "none" ? null : value,
                              compare: value === "none" ? null : draft.compare,
                            })
                          }
                          options={[
                            { value: "none", label: r.noDate },
                            ...(sourceTable.data?.columns ?? [])
                              .filter((c) => c.type === "date")
                              .map((c) => ({ value: c.key, label: c.title })),
                          ]}
                        />
                      </>
                    )}
                    <Select
                      label={r.compare}
                      value={draft.compare ?? "none"}
                      onChange={(value) =>
                        change({
                          compare:
                            value === "none"
                              ? null
                              : (value as Query["compare"]),
                        })
                      }
                      options={[
                        { value: "none", label: r.none },
                        ...(!ai || draft.date_column
                          ? [
                              {
                                value: "previous_period",
                                label: r.previous_period,
                              },
                              {
                                value: "previous_year",
                                label: r.previous_year,
                              },
                            ]
                          : []),
                      ]}
                    />
                  </>
                )}
                {index === 2 && (
                  <>
                    <Tabs
                      layout="grid"
                      value={kind ?? "table"}
                      onChange={(value) => {
                        setKind(value as Kind | "auto");
                        if (value === "pivot")
                          change({ dimensions: dimensions.slice(0, 2) });
                      }}
                      items={[
                        ["auto", chartCopy.auto],
                        ...Object.entries(r.kinds),
                      ].map(([value, label]) => ({
                        value,
                        label,
                      }))}
                    />
                    <Select
                      label={r.order}
                      value={draft.sort?.[0]?.key ?? "none"}
                      onChange={(key) =>
                        change({
                          sort:
                            key === "none" ? [] : [{ key, direction: "desc" }],
                        })
                      }
                      options={[
                        { value: "none", label: r.noOrder },
                        ...[...effective.metrics, ...dimensions].map(
                          (value) => ({
                            value,
                            label:
                              catalog.data?.metrics.find((m) => m.key === value)
                                ?.name ??
                              catalog.data?.dimensions.find(
                                (d) => d.key === value,
                              )?.name ??
                              value,
                          }),
                        ),
                      ]}
                    />
                    {!!draft.sort?.length && (
                      <Select
                        label={r.sort}
                        value={draft.sort[0].direction ?? "desc"}
                        onChange={(value) =>
                          change({
                            sort: [
                              {
                                key: draft.sort![0].key,
                                direction: value as "asc" | "desc",
                              },
                            ],
                          })
                        }
                        options={[
                          { value: "asc", label: r.asc },
                          { value: "desc", label: r.desc },
                        ]}
                      />
                    )}
                    <Input
                      label={r.limit}
                      type="number"
                      min={1}
                      max={1000}
                      value={draft.limit ?? 100}
                      onChange={(e) =>
                        change({
                          limit: Math.max(
                            1,
                            Math.min(1000, Number(e.target.value)),
                          ),
                        })
                      }
                    />
                  </>
                )}
              </div>
            </details>
          ))}
        </aside>
        <Card>
          <div className="stack r3-result">
            <div className="r3-result-heading">
              <Input
                label={r.name}
                maxLength={200}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <p className="small muted">{periodSummary(effective.period)}</p>
            </div>
            <div className="row r3-actions no-print">
              {writable && (
                <Button
                  variant="primary"
                  disabled={
                    action.busy ||
                    !name.trim() ||
                    !valid ||
                    !query.data ||
                    query.isFetching ||
                    conflict
                  }
                  onClick={save}
                >
                  {document ? r.update : r.save}
                </Button>
              )}
              {writable && (
                <Button
                  disabled={!document || dirty}
                  title={!document || dirty ? u.saveFirst : undefined}
                  onClick={() => setAdd(true)}
                >
                  {u.addDashboard}
                </Button>
              )}
              <ExportButton
                label={u.export}
                disabled={!valid || !query.data || query.isFetching}
                run={() =>
                  response(
                    api.POST("/v3/reports/export", {
                      body: effective,
                      params: {
                        query: {
                          view: gridView,
                          table_id: gridView
                            ? `report.${document?.id ?? "preview"}.${gridView}`
                            : undefined,
                        },
                      },
                    }),
                  )
                }
              />
              {effectiveRoles(me).some((role) => ["head", "admin"].includes(role)) &&
                writable && (
                  <Button
                    disabled={!document || dirty}
                    title={!document || dirty ? u.saveFirst : undefined}
                    onClick={() => setScheduleSignal((v) => v + 1)}
                  >
                    {u.schedule}
                  </Button>
                )}
              <PrintButton disabled={!query.data} />
            </div>
            {owner && (
              <details>
                <summary>
                  {r.access} · {access === "team" ? r.team : r.private}
                </summary>
                <div className="field-with-help">
                  <Select
                    label={r.access}
                    value={access}
                    onChange={setAccess}
                    options={[
                      { value: "private", label: r.private },
                      { value: "team", label: r.team },
                    ]}
                  />
                  <FieldHelp title={r.access} text={fieldHelp.reportAccess} />
                </div>
              </details>
            )}
            {writable && (!document || dirty) && <p className="small muted">{u.saveFirst}</p>}
            {dirty && <p className="small muted">{r.unsaved}</p>}
            {conflict ? (
              <div role="alert">
                <p>{u.reportConflict}</p>
                <Button onClick={() => window.location.reload()}>
                  {u.reload}
                </Button>
              </div>
            ) : (
              action.error && <p role="alert">{action.error}</p>
            )}
            {!effective.metrics.length ? (
              <EmptyState
                title={u.examples}
                reason={u.exampleHint}
                action={examples}
              />
            ) : (
              valid && (
                <>
                  <State query={query} />
                  {query.data && (
                    <PrintArea
                      title={name}
                      period={periodSummary(effective.period)}
                      calculatedAt={query.dataUpdatedAt}
                    >
                      {query.data.source === "system" && <SourceFreshness kinds={["sales", "finance"]}
                        providers={effective.filters?.provider?.map(String)} />}
                      <ReportResult
                        chartId={`report.${document?.id ?? "preview"}.${kind}`}
                        reportQuery={effective}
                        initialSettings={transfer?.settings}
                        emptyAction={examples}
                        data={query.data}
                        catalog={catalog.data!}
                        kind={kind ?? "table"}
                      />
                    </PrintArea>
                  )}
                </>
              )
            )}
          </div>
        </Card>
      </div>
      {add && document && (
        <AddToDashboard
          me={me}
          document={document}
          close={() => setAdd(false)}
          go={go}
        />
      )}
      {document && (
        <Automation
          key={`${document.id}:${document.version}`}
          document={document}
          me={me}
          dirty={dirty}
          scheduleSignal={scheduleSignal}
        />
      )}
    </>
  );
}
