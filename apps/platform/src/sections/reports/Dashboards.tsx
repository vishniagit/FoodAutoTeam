import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { DrillLink } from "../../experience/Navigation";
import { p23 } from "../../i18n/p23";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import {
  Button,
  Input,
  Select,
  Toolbar,
  EmptyState,
} from "../../ui/primitives";
import { response, State, useAction } from "../tables/shared";
import { r } from "./copy";
import {
  canEdit,
  lastFullMonth,
  period as queryPeriod,
  moveWidget,
  reportKey,
  type Document,
  type Widget,
} from "./model";
import ReportResult from "./ReportResult";
import { ExportButton, PrintArea, PrintButton } from "./ExportPrint";
import PeriodPicker, { periodLabel } from "../../ui/PeriodPicker";
import { output } from "./export-copy";
export default function Dashboards({
  me,
  reports,
}: {
  me: Me;
  reports: Document[];
}) {
  const query = useQuery({
    queryKey: [...reportKey, "dashboards"],
    queryFn: () => response(api.GET("/v3/dashboards")),
    staleTime: 30_000,
  });
  const [id, setId] = useState(""),
    [newName, setNewName] = useState("");
  const action = useAction(reportKey),
    document = query.data?.items.find((d) => d.id === id);
  return (
    <div className="stack">
      <Toolbar>
        <Select
          label={r.dashboards}
          value={id || "none"}
          onChange={(v) => setId(v === "none" ? "" : v)}
          options={[
            { value: "none", label: r.dashboards },
            ...(query.data?.items ?? []).map((d) => ({
              value: d.id,
              label: d.name,
            })),
          ]}
        />
        {me.permissions.includes("reports.write") && (
          <>
            <Input
              label={r.dashboardName}
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
            <Button
              disabled={action.busy || !newName}
              onClick={() =>
                void action.run(
                  () =>
                    response(
                      api.POST("/v3/dashboards", {
                        body: {
                          name: newName,
                          widgets: [],
                          acl: { read: [], write: [] },
                        },
                      }),
                    ),
                  (doc) => setId(doc.id),
                )
              }
            >
              {r.createDashboard}
            </Button>
          </>
        )}
      </Toolbar>
      <State query={query} />
      {document && (
        <Dashboard
          key={`${document.id}:${document.version}`}
          document={document}
          reports={reports}
          writable={canEdit(document, me)}
          owner={document.owner === me.id || me.roles.includes("admin")}
          removed={() => setId("")}
        />
      )}
    </div>
  );
}
function Dashboard({
  document,
  reports,
  writable,
  owner,
  removed,
}: {
  document: Document;
  reports: Document[];
  writable: boolean;
  owner: boolean;
  removed: () => void;
}) {
  const [widgets, setWidgets] = useState<Widget[]>(document.widgets ?? []),
    [name, setName] = useState(document.name),
    [reportId, setReportId] = useState(reports[0]?.id ?? ""),
    [access, setAccess] = useState(
      document.acl.read?.length ? "team" : "private",
    );
  const [override, setOverride] = useState<string | null>(null);
  const action = useAction(reportKey),
    update = (i: number, value: Widget) =>
      setWidgets((items) => items.map((old, n) => (n === i ? value : old)));
  return (
    <div className="stack">
      <Toolbar>
        <Input
          label={r.dashboardName}
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={!writable}
        />
        <ExportButton
          disabled={
            override !== null ||
            JSON.stringify(widgets) !==
              JSON.stringify(document.widgets ?? []) ||
            name !== document.name
          }
          run={() =>
            response(
              api.POST("/v3/dashboards/{identity}/export", {
                params: { path: { identity: document.id } },
              }),
            )
          }
        />
        <PrintButton disabled={widgets.length === 0} />
        {override ? (
          <>
            <PeriodPicker
              mode="period"
              label={r.dashboardPeriod}
              value={override}
              onChange={setOverride}
            />
            <Button onClick={() => setOverride(null)}>{r.savedPeriods}</Button>
          </>
        ) : (
          <Button
            onClick={() => {
              const p = lastFullMonth();
              setOverride(`${p.since}:${p.until}`);
            }}
          >
            {r.dashboardPeriod}
          </Button>
        )}
        <span className="small muted no-print">{output.savedOnly}</span>
        {writable && (
          <>
            <Select
              label={r.report}
              value={reportId || "none"}
              onChange={setReportId}
              options={
                reports.length
                  ? reports.map((doc) => ({ value: doc.id, label: doc.name }))
                  : [{ value: "none", label: r.noReports }]
              }
            />
            <Button
              disabled={!reportId || widgets.length >= 50}
              onClick={() =>
                setWidgets((v) => [
                  ...v,
                  {
                    report_id: reportId,
                    x: 0,
                    y: v.reduce(
                      (max, w) => Math.max(max, (w.y ?? 0) + (w.height ?? 4)),
                      0,
                    ),
                    width: 6,
                    height: 6,
                  },
                ])
              }
            >
              {r.addWidget}
            </Button>
            <Button
              disabled={action.busy || !name}
              onClick={() =>
                void action.run(() =>
                  response(
                    api.PUT("/v3/dashboards/{identity}", {
                      params: { path: { identity: document.id } },
                      body: {
                        name,
                        widgets,
                        version: document.version,
                        acl: owner
                          ? access === "team"
                            ? {
                                read: [
                                  "head",
                                  "marketplace_manager",
                                  "designer",
                                ],
                                write: ["head"],
                              }
                            : { read: [], write: [] }
                          : document.acl,
                      },
                    }),
                  ),
                )
              }
            >
              {r.saveDashboard}
            </Button>
            <Button
              variant="danger"
              disabled={action.busy}
              onClick={() => {
                if (window.confirm(r.confirm))
                  void action.run(
                    () =>
                      response(
                        api.DELETE("/v3/dashboards/{identity}", {
                          params: { path: { identity: document.id } },
                          body: { version: document.version },
                        }),
                      ),
                    removed,
                  );
              }}
            >
              {r.remove}
            </Button>
          </>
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
      </Toolbar>
      <p className="muted small">{r.drag}</p>
      {!widgets.length && <EmptyState reason={r.addWidget} />}
      <PrintArea
        title={name}
        period={reports
          .filter((r) => widgets.some((w) => w.report_id === r.id))
          .map((r) =>
            r.query
              ? periodLabel(`${r.query.period.since}:${r.query.period.until}`)
              : "",
          )
          .join("; ")}
      >
        <ScreenLayout
          page={`dashboard:${document.id}`}
          defaultGrid={{
            className: "p89-dashboard",
            onDragOver: (e) => {
              if (writable) e.preventDefault();
            },
            onDrop: (e) => {
              if (!writable) return;
              e.preventDefault();
              const raw = e.dataTransfer.getData("application/slimteam-widget");
              if (!raw) return;
              const index = Number(raw);
              if (!Number.isInteger(index) || !widgets[index]) return;
              const rect = e.currentTarget.getBoundingClientRect();
              update(
                index,
                moveWidget(
                  widgets[index],
                  ((e.clientX - rect.left) / rect.width) * 12,
                  (e.clientY - rect.top) / 116,
                ),
              );
            },
          }}
        >
          {widgets.map((widget, i) => (
            <ScreenBlock
              key={`${widget.report_id}:${i}`}
              id={`widget:${widget.report_id}:${i}`}
              title={
                reports.find((doc) => doc.id === widget.report_id)?.name ??
                r.report
              }
              defaultWidth={
                (widget.width ?? 6) >= 12
                  ? "full"
                  : (widget.width ?? 6) >= 6
                    ? "half"
                    : "third"
              }
            >
              <article
                className="p89-widget stack"
                key={`${widget.report_id}:${i}`}
                style={{
                  gridColumn: `${(widget.x ?? 0) + 1} / span ${widget.width ?? 6}`,
                  gridRow: `${(widget.y ?? 0) + 1} / span ${widget.height ?? 4}`,
                }}
              >
                <Toolbar>
                  {writable && (
                    <Button
                      draggable
                      onDragStart={(e) =>
                        e.dataTransfer.setData(
                          "application/slimteam-widget",
                          String(i),
                        )
                      }
                      aria-label={`${r.drag} ${i + 1}`}
                    >
                      ↕
                    </Button>
                  )}
                  <strong>
                    {reports.find((doc) => doc.id === widget.report_id)?.name ??
                      r.report}
                  </strong>
                </Toolbar>
                {writable && (
                  <div className="p89-widget-fields">
                    {(["x", "y", "width", "height"] as const).map((key) => (
                      <Input
                        key={key}
                        label={`${r[key]} ${i + 1}`}
                        type="number"
                        min={key === "x" || key === "y" ? 0 : 1}
                        max={
                          key === "x"
                            ? 12 - (widget.width ?? 6)
                            : key === "width"
                              ? 12 - (widget.x ?? 0)
                              : key === "height"
                                ? 30
                                : 1000
                        }
                        value={widget[key]}
                        onChange={(e) =>
                          update(i, {
                            ...widget,
                            [key]: Math.max(
                              key === "x" || key === "y" ? 0 : 1,
                              Math.min(
                                key === "x"
                                  ? 12 - (widget.width ?? 6)
                                  : key === "width"
                                    ? 12 - (widget.x ?? 0)
                                    : key === "height"
                                      ? 30
                                      : 1000,
                                Number(e.target.value),
                              ),
                            ),
                          })
                        }
                      />
                    ))}
                    <Button
                      onClick={() =>
                        setWidgets((v) => v.filter((_, n) => n !== i))
                      }
                    >
                      {r.removeWidget}
                    </Button>
                  </div>
                )}
                <DrillLink
                  href={`/reports/${encodeURIComponent(widget.report_id)}`}
                  title={p23.open}
                  object={{
                    kind: "report",
                    id: widget.report_id,
                    title:
                      reports.find((doc) => doc.id === widget.report_id)
                        ?.name ?? r.report,
                  }}
                />
                <WidgetResult id={widget.report_id} override={override} />
              </article>
            </ScreenBlock>
          ))}
        </ScreenLayout>
      </PrintArea>
    </div>
  );
}
function WidgetResult({
  id,
  override,
}: {
  id: string;
  override: string | null;
}) {
  const doc = useQuery({
    queryKey: [...reportKey, id, "document"],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    staleTime: 30_000,
  });
  const catalog = useQuery({
    queryKey: [...reportKey, "catalog", doc.data?.query?.source],
    queryFn: () =>
      response(
        api.GET("/v3/reports/catalog", {
          params: { query: { source: doc.data?.query?.source } },
        }),
      ),
    enabled: !!doc.data?.query,
    staleTime: 30_000,
  });
  const effective = doc.data?.query
    ? {
        ...doc.data.query,
        ...(override ? { period: queryPeriod(override) } : {}),
      }
    : undefined;
  const query = useQuery({
    queryKey: [...reportKey, "query", effective],
    queryFn: () =>
      response(api.POST("/v3/reports/query", { body: effective! })),
    enabled: !!doc.data?.query && !!catalog.data,
    staleTime: 30_000,
  });
  return (
    <>
      <State query={doc} />
      {doc.data && (
        <>
          <State query={catalog} />
          {catalog.data && (
            <>
              <State query={query} />
              {query.data && (
                <>
                  <p className="p17-widget-stamp muted small">
                    {periodLabel(
                      `${query.data.period.since}:${query.data.period.until}`,
                    )}{" "}
                    · {output.calculated}:{" "}
                    {new Date(query.dataUpdatedAt).toLocaleString("ru-RU")}
                  </p>
                  <ReportResult
                    chartId={`dashboard.report.${id}`}
                    reportQuery={effective}
                    data={query.data}
                    catalog={catalog.data}
                    kind={doc.data.kind ?? "table"}
                  />
                </>
              )}
            </>
          )}
        </>
      )}
    </>
  );
}
