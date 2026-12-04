import { BlockMenu } from "../../ui/BlockMenu";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { FormSection } from "../../ui/primitives";
import { a9 } from "../../i18n/a9";
import { tableTemplates } from "./templates";
import { aiResponse } from "../ai-data/job";
import { system } from "../../i18n/system";
import { Toolbar } from "../../ui/primitives";
import { Suspense, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me, SearchItem } from "../../shell/model";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Skeleton,
  Badge,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { useAddressTab } from "../../experience/Navigation";
import { Tabs } from "../../ui/ContentTabs";
import { t } from "./copy";
import { tableKey, type Table } from "./model";
import { response, State, useAction } from "./shared";
import "./tables.css";
import TablesIntro from "./TablesIntro";
import TemplateGallery from "./TemplateGallery";
import { t24 } from "../../i18n/t24";
const scopes = ["all", "own", "shared", "system"] as const;
const TableScreen = lazy(() => import("./TableScreen"));
export default function Tables({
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
  const query = useQuery({
    queryKey: [...tableKey, "list"],
    queryFn: () => response(api.GET("/v3/tables")),
    staleTime: 30_000,
  });
  const [scope, setScope] = useAddressTab(scopes, "all");
  const [creating, setCreating] = useState(false),
    [name, setName] = useState("");
  const [template, setTemplate] = useState("blank");
  const action = useAction(tableKey);
  const open = (table: Table) =>
    select({ id: table.id, kind: "table", title: table.name });
  if (id)
    return (
      <Suspense fallback={<Skeleton rows={6} />}>
        <TableScreen key={id} id={id} me={me} go={go} />
      </Suspense>
    );
  // No own or shared tables yet: the explainer by example comes first, then the gallery.
  const firstTime = !!query.data && !query.data.items.some((table) => table.source_kind !== "system");
  const rows = query.data?.items.filter(
    (table) =>
      scope === "all" ||
      (scope === "system"
        ? table.source_kind === "system"
        : table.source_kind !== "system" &&
          (scope === "own" ? table.owner === me.id : table.owner !== me.id)),
  );
  return (
    <BlockMenu kind="table"><div className="stack p89-tables" data-testid="tables-list">
      <Toolbar>
        <Tabs
          value={scope}
          label={t.scope}
          onChange={(value) => {
            const next = scopes.find((tab) => tab === value);
            if (next) setScope(next);
          }}
          items={scopes.map((value) => ({ value, label: t[value] }))}
        />
        <span className="grow" />
        {me.permissions.includes("tables.write") && (
          <>
            <Button onClick={() => go("/settings?tab=import&target=tables")}>{t.import}</Button>
            <Button variant="primary" onClick={() => setCreating(true)}>
              {t.create}
            </Button>
          </>
        )}
      </Toolbar>
      {scope === "all" && <TablesIntro go={go} empty={firstTime} />}
      <State query={query} />
      {action.error && <p role="alert">{action.error}</p>}
      {rows?.length === 0 && <EmptyState title={t.noTables} reason={t.scopeEmpty[scope]} />}
      <ul className="p89-table-list">
        {rows?.map((table) => (
          <li key={table.id}>
            <Card>
              {/* Own wrapper: the block «⋯» trigger is not in the title's button group (block rules §9). */}
              <div className="t24-card-main">
              <button className="p89-open" onClick={() => open(table)}>
                <strong title={table.name}>{table.name}</strong>
                <span className="muted small">
                  {table.source_kind === "system"
                    ? system.automaticSource
                    : table.description}
                </span>
              </button>
              </div>
              <Badge>
                {table.source_kind === "system"
                  ? t.system
                  : table.owner === me.id
                    ? t.own
                    : t.shared}
              </Badge>
              {table.binding?.target === "product_costs" && (
                <Badge tone="info">{t.binding}</Badge>
              )}
              {table.binding?.target === "source_sync" && (
                <Badge tone="info">{t24.source.label}: {String(table.binding.source_title ?? "")}</Badge>
              )}
              {table.source_kind === "system" &&
                me.permissions.includes("tables.write") && (
                  <Button
                    disabled={action.busy}
                    title={t24.copyHint}
                    onClick={() =>
                      void action.run(
                        () =>
                          aiResponse(
                            api.POST("/v3/tables/{identity}/copy", {
                              params: { path: { identity: table.id } },
                              body: { name: table.name, refresh: true },
                            }),
                          ),
                        open,
                      )
                    }
                  >
                    {t24.copy}
                  </Button>
                )}
            </Card>
          </li>
        ))}
      </ul>
      {scope === "all" && me.permissions.includes("tables.write") && <TemplateGallery open={open} />}
      <Dialog
        open={creating}
        onOpenChange={setCreating}
        title={t.create}
        description={t.description}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void action.run(
              async () => {
                const table = await response(
                  api.POST("/v3/tables", {
                    body: {
                      name,
                      description: "",
                      acl: { read: [], write: [] },
                    },
                  }),
                );
                try {
                  for (const [position, column] of (
                    tableTemplates.find((v) => v.id === template)?.columns ?? []
                  ).entries())
                    await response(
                      api.POST("/v3/tables/{identity}/columns", {
                        params: { path: { identity: table.id } },
                        body: { ...column, position },
                      }),
                    );
                  return table;
                } catch (error) {
                  // Remove an incomplete template using the same versioned API.
                  const current = await response(
                    api.GET("/v3/tables/{identity}", {
                      params: { path: { identity: table.id } },
                    }),
                  );
                  await response(
                    api.DELETE("/v3/tables/{identity}", {
                      params: { path: { identity: table.id } },
                      body: { version: current.version },
                    }),
                  );
                  throw error;
                }
              },
              (table) => {
                setCreating(false);
                open(table);
              },
            );
          }}
        >
          <FormSection>
            <Select
              label={a9.tableTemplate}
              value={template}
              onChange={(value) => {
                setTemplate(value);
                const choice = tableTemplates.find((v) => v.id === value);
                if (choice) setName(choice.title);
              }}
              options={[
                { value: "blank", label: a9.blank },
                ...tableTemplates.map((v) => ({ value: v.id, label: v.title })),
              ]}
            />
            <Input
              label={t.name}
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={200}
            />
            {action.error && <p role="alert">{action.error}</p>}
            <Button variant="primary" disabled={action.busy}>
              {t.create}
            </Button>
          </FormSection>
        </form>
      </Dialog>
    </div></BlockMenu>
  );
}
