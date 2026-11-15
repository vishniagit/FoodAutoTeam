import { starterReports, starterQuery } from "./starters";
import { useState, type ComponentProps } from "react";
import { Info } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select as BaseSelect,
  Tooltip,
  Badge,
} from "../../ui/primitives";
import { Tabs } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import { tableKey } from "../tables/model";
import { response, State, useAction } from "../tables/shared";
import { r } from "./copy";
import {
  canEdit,
  defaultQuery,
  period,
  reportKey,
  type Query,
  type Kind,
  type Document,
} from "./model";
import ReportResult from "./ReportResult";
import Automation from "./Automation";
import { ExportButton, PrintArea, PrintButton } from "./ExportPrint";
import { periodLabel } from "../../ui/PeriodPicker";
import { output } from "./export-copy";
import { readChartTransfer } from "../../ui/ChartTransfer";
function Select({
  hint,
  ...props
}: ComponentProps<typeof BaseSelect> & { hint?: string }) {
  return (
    <div className="field p1089-select">
      <span>
        {props.label}
        {hint && (
          <Tooltip text={hint}>
            <Button variant="ghost" aria-label={r.metricHelp}>
              <Info size={14} />
            </Button>
          </Tooltip>
        )}
      </span>
      <BaseSelect {...props} />
    </div>
  );
}
export default function Builder({
  me,
  id,
  open,
}: {
  me: Me;
  id?: string;
  open: (doc: { id: string; name: string }) => void;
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
  return <Editor key={id ?? "new"} me={me} document={doc.data} open={open} />;
}
function Editor({
  me,
  document,
  open,
}: {
  me: Me;
  document?: Document;
  open: (doc: { id: string; name: string }) => void;
}) {
  const [transfer] = useState(() =>
    document ? null : readChartTransfer(`${me.tenant_id}:${me.id}`),
  );
  const [draft, setDraft] = useState<Query>(
      document?.query ?? transfer?.query ?? starterQuery(new URLSearchParams(location.search).get("template")) ?? defaultQuery,
    ),
    [name, setName] = useState(document?.name ?? transfer?.label ?? starterReports.find(item=>item.id === new URLSearchParams(location.search).get("template"))?.label ?? r.new),
    [kind, setKind] = useState<Kind>(
      (document?.kind as Kind) ??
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
          : "bar"),
    ),
    [access, setAccess] = useState(
      document?.acl.read?.length ? "team" : "private",
    ),
    [range, setRange] = useState(`${draft.period.since}:${draft.period.until}`);
  const [filterKey, setFilterKey] = useState(""),
    [filterValue, setFilterValue] = useState("");
  const tables = useQuery({
    queryKey: [...tableKey, "list"],
    queryFn: () => response(api.GET("/v3/tables")),
    staleTime: 30_000,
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
  const sourceTable = useQuery({
    queryKey: [...tableKey, draft.source, "report-columns"],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: draft.source!.slice(9) } },
        }),
      ),
    enabled: !!draft.source?.startsWith("ai_table:"),
  });
  const metrics = draft.metrics.filter((key) =>
    catalog.data?.metrics.some((m) => m.key === key),
  );
  const effective: Query = {
    ...draft,
    metrics: metrics.length
      ? metrics
      : (catalog.data?.metrics.slice(0, 1).map((m) => m.key) ?? []),
    dimensions:
      draft.dimensions?.filter((key) =>
        catalog.data?.dimensions.some(
          (d) => d.key === key && d.available !== false,
        ),
      ) ?? [],
  };
  const query = useQuery({
    queryKey: [...reportKey, "query", effective],
    queryFn: () => response(api.POST("/v3/reports/query", { body: effective })),
    enabled: !!catalog.data && effective.metrics.length > 0,
    staleTime: 30_000,
  });
  const action = useAction(reportKey),
    writable = document
      ? canEdit(document, me)
      : me.permissions.includes("reports.write");
  const owner =
    !document || document.owner === me.id || me.roles.includes("admin");
  const change = (patch: Partial<Query>) =>
    setDraft((v) => ({ ...v, ...patch }));
  const dirty =
    !!document &&
    (name !== document.name ||
      kind !== document.kind ||
      JSON.stringify(effective) !== JSON.stringify(document.query));
  function save() {
    const body = {
      name,
      query: effective,
      kind,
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
      () =>
        document
          ? response(
              api.PUT("/v3/reports/{identity}", {
                params: { path: { identity: document.id } },
                body: { ...body, version: document.version },
              }),
            )
          : response(api.POST("/v3/reports", { body })),
      open,
    );
  }
  return (
    <>
      <div className="report-layout">
        <Card title={r.settings}>
          <div className="stack">
            <Input
              label={r.name}
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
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
                ...(tables.data?.items ?? [])
                  .filter((t) => t.source_kind === "user")
                  .map((t) => ({ value: `ai_table:${t.id}`, label: t.name })),
              ]}
            />
            <State query={catalog} />
            {catalog.data && (
              <>
                <Select
                  label={r.metric}
                  hint={[
                    catalog.data.metrics
                      .find((m) => m.key === effective.metrics[0])
                      ?.description.replace(
                        /[,;]?\s*money_v2(?:\.[a-z_]+)?\.?/g,
                        ".",
                      ),
                    ...(query.data?.notes.filter((note) =>
                      note.startsWith(r.financialNote),
                    ) ?? []),
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  value={effective.metrics[0] ?? "none"}
                  onChange={(key) =>
                    change({
                      metrics: [
                        key,
                        ...effective.metrics.slice(1).filter((k) => k !== key),
                      ],
                    })
                  }
                  options={catalog.data.metrics.map((m) => ({
                    value: m.key,
                    label: m.name,
                  }))}
                />
                <details>
                  <summary>
                    {r.moreMetrics} · {effective.metrics.length}
                  </summary>
                  <fieldset className="p89-options">
                    <legend>{r.metrics}</legend>
                    {catalog.data.metrics.map((m) => (
                      <label
                        key={m.key}
                        className="p89-option"
                        title={`${m.description} · ${m.formula}`}
                      >
                        <Checkbox
                          label={m.name}
                          checked={effective.metrics.includes(m.key)}
                          onChange={(checked) =>
                            change({
                              metrics: checked
                                ? [...effective.metrics, m.key]
                                : effective.metrics.filter(
                                    (key) => key !== m.key,
                                  ),
                            })
                          }
                        />
                        <span>
                          {m.name} <small className="muted">{m.unit}</small>
                        </span>
                        <small>
                          {m.description.replace(
                            /[,;]?\s*money_v2(?:\.[a-z_]+)?\.?/g,
                            ".",
                          )}
                        </small>
                      </label>
                    ))}
                  </fieldset>
                </details>
                <Select
                  label={r.dimension}
                  value={effective.dimensions?.[0] ?? "none"}
                  onChange={(key) =>
                    change({
                      dimensions:
                        key === "none"
                          ? []
                          : [
                              key,
                              ...(effective.dimensions
                                ?.slice(1)
                                .filter((k) => k !== key) ?? []),
                            ],
                    })
                  }
                  options={[
                    { value: "none", label: r.noDimension },
                    ...catalog.data.dimensions
                      .filter((d) => d.available !== false)
                      .map((d) => ({ value: d.key, label: d.name })),
                  ]}
                />
                <details>
                  <summary>
                    {r.moreDimensions} · {effective.dimensions?.length ?? 0}
                  </summary>
                  <fieldset className="p89-options">
                    <legend>{r.dimensions}</legend>
                    {catalog.data.dimensions.map((d) => (
                      <label
                        key={d.key}
                        className="p89-option"
                        title={d.description}
                      >
                        <Checkbox
                          label={d.name}
                          checked={
                            effective.dimensions?.includes(d.key) ?? false
                          }
                          onChange={(checked) => {
                            if (d.available !== false)
                              change({
                                dimensions: checked
                                  ? [...(effective.dimensions ?? []), d.key]
                                  : effective.dimensions?.filter(
                                      (key) => key !== d.key,
                                    ),
                              });
                          }}
                        />
                        <span>
                          {d.name}
                          {d.available === false ? ` · ${r.unavailable}` : ""}
                        </span>
                      </label>
                    ))}
                  </fieldset>
                </details>
              </>
            )}
            {catalog.data?.metrics.length === 0 && <p>{r.noMetrics}</p>}
            <div className="field">
              <span>{r.period}</span>
              <PeriodPicker
                mode="period"
                label={r.period}
                value={range}
                onChange={(value) => {
                  setRange(value);
                  change({ period: period(value) });
                }}
              />
            </div>
            {draft.source?.startsWith("ai_table:") && (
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
            )}
            <Select
              label={r.compare}
              value={draft.compare ?? "none"}
              onChange={(value) =>
                change({
                  compare:
                    value === "none" ? null : (value as Query["compare"]),
                })
              }
              options={[
                { value: "none", label: r.none },
                ...(!draft.source?.startsWith("ai_table:") || draft.date_column
                  ? [
                      { value: "previous_period", label: r.previous_period },
                      { value: "previous_year", label: r.previous_year },
                    ]
                  : []),
              ]}
            />
            <details>
              <summary>{r.filter}</summary>
              <div className="stack">
                <Select
                  label={r.filterDimension}
                  value={
                    filterKey || catalog.data?.dimensions[0]?.key || "none"
                  }
                  onChange={setFilterKey}
                  options={
                    catalog.data?.dimensions.map((d) => ({
                      value: d.key,
                      label: d.name,
                    })) ?? []
                  }
                />
                <Input
                  label={r.filterValues}
                  value={filterValue}
                  onChange={(e) => setFilterValue(e.target.value)}
                />
                <Button
                  disabled={!filterValue}
                  onClick={() => {
                    const key = filterKey || catalog.data?.dimensions[0]?.key;
                    if (key)
                      change({
                        filters: {
                          ...draft.filters,
                          [key]: filterValue.split(",").map((v) => v.trim()),
                        },
                      });
                  }}
                >
                  {r.addFilter}
                </Button>
                {Object.entries(draft.filters ?? {}).map(([key, values]) => (
                  <Badge key={key}>
                    {catalog.data?.dimensions.find((d) => d.key === key)
                      ?.name ?? key}
                    : {values.map(String).join(", ")}
                  </Badge>
                ))}
                <Button onClick={() => change({ filters: {} })}>
                  {r.reset}
                </Button>
              </div>
            </details>
            <Select
              label={r.order}
              value={draft.sort?.[0]?.key ?? "none"}
              onChange={(key) =>
                change({
                  sort: key === "none" ? [] : [{ key, direction: "desc" }],
                })
              }
              options={[
                { value: "none", label: r.noOrder },
                ...[...effective.metrics, ...(effective.dimensions ?? [])].map(
                  (value) => ({
                    value,
                    label:
                      catalog.data?.metrics.find((m) => m.key === value)
                        ?.name ??
                      catalog.data?.dimensions.find((d) => d.key === value)
                        ?.name ??
                      value,
                  }),
                ),
              ]}
            />
            {!!draft.sort?.length && (
              <Select
                label={r.sort}
                value={draft.sort[0].direction ?? "desc"}
                onChange={(v) =>
                  change({
                    sort: [
                      {
                        key: draft.sort![0].key,
                        direction: v as "asc" | "desc",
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
            {owner && (
              <Select
                label={r.access}
                value={access}
                onChange={setAccess}
                options={[
                  { value: "private", label: r.private },
                  { value: "team", label: r.team },
                ]}
              />
            )}
            {writable && (
              <Button
                variant="primary"
                disabled={
                  action.busy ||
                  !name ||
                  !effective.metrics.length ||
                  !query.data ||
                  query.isFetching
                }
                onClick={save}
              >
                {document ? r.update : r.save}
              </Button>
            )}
            {dirty && <p className="small muted">{r.unsaved}</p>}
            {action.error && <p role="alert">{action.error}</p>}
          </div>
        </Card>
        <Card title={name}>
          <div className="row no-print">
            <ExportButton
              disabled={!query.data}
              run={() =>
                response(api.POST("/v3/reports/export", { body: effective }))
              }
            />
            {document && (
              <ExportButton
                label={output.savedOnly}
                run={() =>
                  response(
                    api.POST("/v3/reports/{identity}/export", {
                      params: { path: { identity: document.id } },
                    }),
                  )
                }
              />
            )}
            <PrintButton disabled={!query.data} />
          </div>
          <div className="stack">
            <Tabs
              value={kind ?? "table"}
              onChange={(v) => setKind(v as Kind)}
              items={Object.entries(r.kinds).map(([value, label]) => ({
                value,
                label,
              }))}
            />
            {catalog.data && effective.metrics.length > 0 && (
              <>
                <State query={query} />
                {query.data && (
                  <PrintArea
                    title={name}
                    period={periodLabel(
                      `${effective.period.since}:${effective.period.until}`,
                    )}
                    calculatedAt={query.dataUpdatedAt}
                  >
                    <ReportResult
                      chartId={`report.${document?.id ?? "preview"}`}
                      reportQuery={effective}
                      initialSettings={transfer?.settings}
                      data={query.data}
                      catalog={catalog.data}
                      kind={kind ?? "table"}
                    />
                  </PrintArea>
                )}
              </>
            )}
          </div>
        </Card>
      </div>
      {document && (
        <Automation
          key={`${document.id}:${document.version}`}
          document={document}
          me={me}
          dirty={dirty}
        />
      )}
    </>
  );
}
