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
import type { components } from "../../api/schema";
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
import { Tabs } from "../../ui/ContentTabs";
import { t } from "./copy";
import { display, tableKey, type Table } from "./model";
import { Data, response, State, useAction } from "./shared";
import "./tables.css";
import TablesIntro from "./TablesIntro";
const TableScreen = lazy(() => import("./TableScreen"));
type Preview = components["schemas"]["ImportPreviewOut"];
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
  const [scope, setScope] = useState(
      () => new URLSearchParams(location.search).get("tab") || "all",
    ),
    [creating, setCreating] = useState(false),
    [importing, setImporting] = useState(false),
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
      <TablesIntro go={go} />
      <Toolbar>
        <Tabs
          value={scope}
          onChange={setScope}
          items={[
            { value: "all", label: t.all },
            { value: "own", label: t.own },
            { value: "shared", label: t.shared },
            { value: "system", label: t.system },
          ]}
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
      <State query={query} />
      {action.error && <p role="alert">{action.error}</p>}
      {rows?.length === 0 && <EmptyState title={t.noTables} reason={t.empty} />}
      <ul className="p89-table-list">
        {rows?.map((table) => (
          <li key={table.id}>
            <Card>
              <button className="p89-open" onClick={() => open(table)}>
                <strong title={table.name}>{table.name}</strong>
                <span className="muted small">
                  {table.source_kind === "system"
                    ? system.automaticSource
                    : table.description}
                </span>
              </button>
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
              {table.source_kind === "system" &&
                ["system:products", "system:sales", "system:expenses"].includes(
                  table.id,
                ) &&
                me.permissions.includes("tables.write") && (
                  <Button
                    disabled={action.busy}
                    title={a9.copyHint}
                    onClick={() =>
                      void action.run(
                        () =>
                          aiResponse(
                            api.POST("/v3/tables/{identity}/copy", {
                              params: { path: { identity: table.id } },
                              body: { name: `${table.name} · ${a9.snapshot}` },
                            }),
                          ),
                        open,
                      )
                    }
                  >
                    {a9.copy}
                  </Button>
                )}
            </Card>
          </li>
        ))}
      </ul>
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
      {importing && <Import open={open} close={() => setImporting(false)} />}
    </div></BlockMenu>
  );
}
function Import({
  open,
  close,
}: {
  open: (table: Table) => void;
  close: () => void;
}) {
  const [file, setFile] = useState<File | null>(null),
    [preview, setPreview] = useState<Preview | null>(null),
    [name, setName] = useState("");
  const action = useAction(tableKey);
  async function inspect(sheet?: string) {
    if (!file) return;
    await action.run(
      () =>
        response(
          api.POST("/v3/tables/import", {
            params: {
              query: { filename: file.name, ...(sheet ? { sheet } : {}) },
            },
            body: "",
            bodySerializer: () => file,
            headers: { "Content-Type": "application/octet-stream" },
          }),
        ),
      setPreview,
    );
  }
  return (
    <Dialog
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.import}
      description={t.formulas}
    >
      <div className="stack">
        <Input
          label={t.file}
          type="file"
          accept=".xlsx,.csv"
          onChange={(e) => {
            const value = e.target.files?.[0] ?? null;
            setFile(value);
            setPreview(null);
            setName(value?.name.replace(/\.(csv|xlsx)$/i, "") ?? "");
          }}
        />
        <Button disabled={!file || action.busy} onClick={() => void inspect()}>
          {t.preview}
        </Button>
        {preview && (
          <>
            <Select
              label={t.sheet}
              value={preview.preview.sheet}
              onChange={(sheet) => void inspect(sheet)}
              options={preview.preview.sheets.map((value) => ({
                value,
                label: value,
              }))}
            />
            <Input
              label={t.name}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <p>
              {t.rows}: {preview.row_count} · {t.errors}:{" "}
              {preview.preview.errors?.length ?? 0} · {t.rounding}:{" "}
              {preview.preview.rounding?.length ?? 0}
            </p>
            <Data tableId="tables.tables.1"
              caption={t.preview}
              headings={preview.preview.columns.map((c) => c.title)}
            >
              {preview.preview.rows.slice(0, 8).map((row, i) => (
                <tr key={i}>
                  {preview.preview.columns.map((c) => (
                    <td key={c.key}>{display(c, row.cells?.[c.key])}</td>
                  ))}
                </tr>
              ))}
            </Data>
            {!!preview.preview.errors?.length && (
              <p role="alert">{JSON.stringify(preview.preview.errors)}</p>
            )}
            <Button
              variant="primary"
              disabled={
                action.busy || !name || !!preview.preview.errors?.length
              }
              onClick={() =>
                void action.run(
                  () =>
                    response(
                      api.POST("/v3/tables/import/apply", {
                        body: {
                          name,
                          preview: preview.preview,
                          preview_hash: preview.preview_hash,
                          acl: { read: [], write: [] },
                        },
                      }),
                    ),
                  (table) => {
                    close();
                    open(table);
                  },
                )
              }
            >
              {t.apply}
            </Button>
          </>
        )}
        {action.error && <p role="alert">{action.error}</p>}
      </div>
    </Dialog>
  );
}
