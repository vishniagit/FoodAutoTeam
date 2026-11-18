import { effectiveRoles } from "../../shell/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { starterReports } from "./starters";
import { Toolbar } from "../../ui/primitives";
import { useScreenState, useScreenParams } from "../../experience/Navigation";
import { Suspense } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me, SearchItem } from "../../shell/model";
import { Context } from "../../lab/context";
import { defaults } from "../../lib/preferences";
import {
  Button,
  Card,
  Skeleton, EmptyState } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { State, response, useAction } from "../tables/shared";
import { canEdit, reportKey } from "./model";
import { r } from "./copy";
import { marketplaceAnalytics as marketplaceCopy } from "./marketplace-analytics-copy";
import "./reports.css";
import { Plus } from "lucide-react";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
const MarketplaceAnalytics = lazy(() => import("./MarketplaceAnalytics"));
const Builder = lazy(() => import("./Builder"));
const Dashboards = lazy(() => import("./Dashboards"));
const ChartTransfer = lazy(() => import("../../ui/ChartTransfer"));
export default function Reports({
  me,
  id,
  select,
  go,
}: {
  me: Me;
  id?: string;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const params = useScreenParams();
  const [tab, setTab] = useScreenState(
    "tab",
    (params) =>
      params.get("tab") || (params.has("chart") ? "builder" : "saved"),
  );
  const marketplace = me.permissions.includes("marketplace_reports.read");
  const reports = useQuery({
    queryKey: [...reportKey, "list"],
    queryFn: () => response(api.GET("/v3/reports")),
    staleTime: 30_000,
  });
  const action = useAction(reportKey);
  const open = (doc: { id: string; name: string }) =>
    select({ id: doc.id, kind: "report", title: doc.name });
  return (
    <Context.Provider
      value={{
        ...defaults,
        ...me.prefs,
        role: effectiveRoles(me)[0],
        theme: document.documentElement.dataset.theme ?? "light",
        chartPatterns: false,
        preference: () => {},
        productId: "",
        navigate: () => {},
        openProduct: () => {},
        inspect: () => {},
      }}
    >
      <ScreenLayout
        page="reports:saved"
        className="stack p89-reports"
        data-testid="reports-screen"
      >
        <Toolbar>
          {id ? (
            <Button onClick={() => go("/reports")}>{r.back}</Button>
          ) : (
            <Tabs
              value={tab}
              onChange={setTab}
              items={[
                { value: "saved", label: r.saved },
                { value: "builder", label: r.builder },
                { value: "dashboards", label: r.dashboards },
                ...(marketplace ? [{ value: "marketplaces", label: marketplaceCopy.tab }] : []),
              ]}
            />
          )}
          <span className="grow" />
          {!id && (
            <Button
              variant="primary"
              className="p89-new-report"
              aria-label={r.new}
              icon={<Plus size={16} aria-hidden="true" />}
              onClick={() => setTab("builder")}
            >
              <span className="p89-new-report-label">{r.new}</span>
            </Button>
          )}
        </Toolbar>
        <Suspense fallback={<Skeleton rows={5} />}>
          {tab === "builder" && (
            <ChartTransfer owner={`${me.tenant_id}:${me.id}`} />
          )}
          {id || tab === "builder" ? (
            <Builder
              key={
                id ?? `new:${params.get("answer") ?? params.get("ask") ?? ""}`
              }
              me={me} id={id} open={open} go={go} />
          ) : tab === "marketplaces" && marketplace ? (
            <MarketplaceAnalytics me={me} select={select} go={go} />
          ) : tab === "dashboards" ? (
            <Dashboards me={me} reports={reports.data?.items ?? []} go={go} />
          ) : (
            <>
              <State query={reports} />
              {reports.data?.items.length === 0 && (
                <EmptyState reason={r.noReports}
                  action={
                    <div className="row p24-wrap">
                      {starterReports.map((starter) => (
                        <Button
                          key={starter.id}
                          onClick={() =>
                            go(`/reports?tab=builder&template=${starter.id}`)
                          }
                        >
                          {starter.label}
                        </Button>
                      ))}
                      <Button
                        variant="primary"
                        onClick={() => setTab("builder")}
                      >
                        {r.new}
                      </Button>
                    </div>
                  }
                />
              )}
              <ScreenBlock id="registry" title={layoutCopy.registry}>
                <div className="p89-report-list">
                {reports.data?.items.map((doc) => (
                  <ContextMenu
                    key={doc.id}
                    label={doc.name}
                    actions={objectActions({
                      open: () => open(doc),
                      tab: () => open(doc),
                      preview: () => open(doc),
                      edit: canEdit(doc, me) ? () => open(doc) : undefined,
                      href: `/reports/${encodeURIComponent(doc.id)}`,
                      code: doc.id,
                    })}
                  >
                    <div data-interaction-row>
                      <Card>
                        <ContextMenuButton />
                        <button
                          className="p89-report-open"
                          onClick={() => open(doc)}
                        >
                          <strong>{doc.name}</strong>
                          <span className="small muted">
                            {r.kinds[doc.kind as keyof typeof r.kinds] ??
                              doc.kind}
                          </span>
                        </button>
                        <Toolbar>
                          {me.permissions.includes("reports.write") && (
                            <Button
                              disabled={action.busy || !doc.query}
                              onClick={() =>
                                void action.run(
                                  () =>
                                    response(
                                      api.POST("/v3/reports", {
                                        body: {
                                          name: `${doc.name} · ${r.copy}`,
                                          query: doc.query!,
                                          kind: doc.kind as keyof typeof r.kinds,
                                          acl: { read: [], write: [] },
                                        },
                                      }),
                                    ),
                                  open,
                                )
                              }
                            >
                              {r.duplicate}
                            </Button>
                          )}
                          {canEdit(doc, me) && (
                            <Button
                              variant="danger"
                              disabled={action.busy}
                              onClick={() => {
                                if (window.confirm(r.confirm))
                                  void action.run(() =>
                                    response(
                                      api.DELETE("/v3/reports/{identity}", {
                                        params: { path: { identity: doc.id },
                                          },
                                        body: { version: doc.version },
                                      }),
                                    ),
                                  );
                              }}
                            >
                              {r.remove}
                            </Button>
                          )}
                        </Toolbar>
                      </Card>
                    </div>
                  </ContextMenu>
                ))}
              </div>
              </ScreenBlock>
            </>
          )}
        </Suspense>
      </ScreenLayout>
    </Context.Provider>
  );
}
