import { ProductTags } from "../settings/ProductTags";
import LifecycleReasons from "../settings/LifecycleReasons";
import { DataTable } from "../../ui/data";
import { useScreenParams } from "../../experience/Navigation";
import { t15 } from "../tasks/t15-copy";
import "../tasks/t15.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Input,
  Select,
  Badge,
  FormSection,
} from "../../ui/primitives";
import { State, Failure, Table } from "../../ui/Operations";
import { Dialog, Menu } from "../../ui/overlays";
import { catalogResult as response } from "../products/catalog-model";
import { x14 as t } from "../../i18n/x14";
import Wizard from "./Wizard";
import type { Target } from "./model";
import "./imports.css";
type Entry = components["schemas"]["DictionaryItem"];
type Kind = "cash" | "brands" | "categories";

export function ImportSettings({ me }: { me: Me }) {
  const [tab, setTab] = useState("wizard");
  const target = useScreenParams().get("target") as Target | null;
  return (
    <div className="stack dashboard-gap x14-settings">
      <div className="x14-actions">
        <Button
          aria-pressed={tab === "wizard"}
          onClick={() => setTab("wizard")}
        >
          {t.title}
        </Button>
        <Button
          aria-pressed={tab === "templates"}
          onClick={() => setTab("templates")}
        >
          {t.templates}
        </Button>
      </div>
      {tab === "wizard" ? (
        <Wizard key={target} me={me} initialTarget={target ?? undefined} />
      ) : (
        <Templates />
      )}
    </div>
  );
}
function Templates() {
  const query = useQuery({
    queryKey: ["platform", "imports", "templates"],
    queryFn: () => response(api.GET("/v3/imports/templates")),
  });
  const [names, setNames] = useState<Record<string, string>>({}),
    [error, setError] = useState<unknown>(),
    [busy, setBusy] = useState(false);
  async function save(
    row: components["schemas"]["TemplateOut"],
    archive = false,
  ) {
    setBusy(true);
    setError(undefined);
    try {
      await response(
        api.PATCH("/v3/imports/templates/{identity}", {
          params: { path: { identity: row.id } },
          body: {
            version: row.version,
            ...(archive
              ? { archived: true }
              : { name: names[row.id] ?? row.name }),
          },
        }),
      );
      await query.refetch();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack dashboard-gap">
      <State query={query} />
      <Failure error={error} />
      {query.data?.items.length === 0 && <p>{t.noTemplates}</p>}
      {query.data?.items.map((row) => (
        <Card key={row.id} title={row.name}>
          <FormSection>
            {row.archived && <Badge>{t.archived}</Badge>}
            <p>
              {row.target} · {row.header_signature.join(" · ")}
            </p>
            <details>
              <summary>{t.readTemplate}</summary>
              <Table
                label={t.readTemplate}
                headings={[t.source, t.field, t.transform]}
              >
                {Object.entries(row.mapping).map(([column, field]) => (
                  <tr key={column}>
                    <td>{column}</td>
                    <td>{field}</td>
                    <td>{JSON.stringify(row.transforms?.[column] ?? {})}</td>
                  </tr>
                ))}
              </Table>
            </details>
            {!row.id.startsWith("builtin:") && !row.archived && (
              <>
                <Input
                  label={t.templateName}
                  value={names[row.id] ?? row.name}
                  onChange={(e) =>
                    setNames({ ...names, [row.id]: e.target.value })
                  }
                />
                <div className="x14-actions">
                  <Button
                    disabled={busy || !(names[row.id] ?? row.name).trim()}
                    onClick={() => void save(row)}
                  >
                    {t.rename}
                  </Button>
                  <Button disabled={busy} onClick={() => void save(row, true)}>
                    {t.archive}
                  </Button>
                </div>
              </>
            )}
          </FormSection>
        </Card>
      ))}
    </div>
  );
}

export function Dictionaries({ me }: { me: Me }) {
  const kinds = (Object.keys(t.dictionaryNames) as Kind[]).filter((k) =>
    me.permissions.includes(k === "cash" ? "finance.read" : "catalog.read"),
  );
  const [kind, setKind] = useState<Kind>(kinds[0] ?? "categories");
  return (
    <div className="stack dashboard-gap x14-settings x14-imports">
      <Dictionary
        key={kind}
        kind={kind}
        choose={
          <Select
            label={t.dictionaries}
            value={kind}
            options={kinds.map((k) => ({
              value: k,
              label: t.dictionaryNames[k],
            }))}
            onChange={(v) => setKind(v as Kind)}
          />
        }
      />
      <p className="muted">{t.constants}</p>
      {me.permissions.includes("catalog.read") && <>
        <LifecycleReasons me={me} />
        <ProductTags writable={me.permissions.includes("catalog.write")} />
      </>}
    </div>
  );
}
function Dictionary({
  kind,
  choose,
}: {
  kind: Kind;
  choose: import("react").ReactNode;
}) {
  const [name, setName] = useState(""),
    [cashKind, setCashKind] =
      useState<components["schemas"]["DictionaryWrite"]["kind"]>("opex");
  const [editing, setEditing] = useState<Entry>(),
    [editName, setEditName] = useState(""),
    [position, setPosition] = useState("0");
  const [merge, setMerge] = useState<Entry>(),
    [destination, setDestination] = useState("");
  const [impact, setImpact] =
    useState<components["schemas"]["DictionaryImpact"]>();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>();
  const query = useQuery({
    queryKey: ["platform", "dictionaries", kind],
    queryFn: () =>
      response(
        api.GET("/v3/dictionaries/{kind}", { params: { path: { kind } } }),
      ),
  });
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      await query.refetch();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  async function edit(
    row: Entry,
    body: components["schemas"]["DictionaryEdit"],
  ) {
    await response(
      api.PATCH("/v3/dictionaries/{kind}/{identity}", {
        params: { path: { kind, identity: row.id } },
        body,
      }),
    );
  }
  const rows = query.data?.items ?? [];
  return (
    <>
      <State query={query} />
      <Failure error={!editing && !merge ? error : undefined} />
      <Card title={t.dictionaryNames[kind]} className="t15-dictionary">
        <FormSection>
          {query.data && !query.data.can_write && <p>{t.readOnly}</p>}
          {query.data && (
            <DataTable
              toolbar={choose}
              emptyState={<p>{t.empty}</p>}
              tableId={`settings.dictionaries.${kind}.t15`}
              caption={t.dictionaryNames[kind]}
              data={rows}
              columns={[
                {
                  accessorKey: "name",
                  header: t.name,
                  cell: ({ row }) => (
                    <span
                      className="t15-dictionary-name"
                      title={row.original.name}
                    >
                      {row.original.name}
                      {row.original.archived && <Badge>{t.archived}</Badge>}
                    </span>
                  ),
                },
                {
                  accessorKey: "references",
                  header: t.references,
                  meta: { numeric: true },
                  cell: ({ row }) => (
                    <span className="t15-dictionary-links">
                      {row.original.references}
                    </span>
                  ),
                },
                {
                  id: "type",
                  header: t15.type,
                  cell: ({ row }) => (
                    <span className="t15-dictionary-type">
                      {row.original.builtin ? t.builtin : t15.own}
                    </span>
                  ),
                },
                {
                  id: "actions",
                  header: t15.actions,
                  cell: ({ row: tableRow }) => {
                    const row = tableRow.original;
                    return (
                      query.data?.can_write && (
                        <Menu
                          trigger={
                            <Button
                              variant="ghost"
                              className="t15-dictionary-actions"
                              aria-label={`${t15.actions}: ${row.name}`}
                            >
                              ⋯
                            </Button>
                          }
                          items={[
                            {
                              label: t.rename,
                              action: () => {
                                setEditing(row);
                                setEditName(row.name);
                                setPosition(String(row.position));
                                setError(undefined);
                              },
                            },
                            ...(!row.builtin && !row.archived
                              ? [
                                  {
                                    label: t.archive,
                                    disabled: busy,
                                    action: () =>
                                      void run(async () => {
                                        await edit(row, {
                                          version: row.version,
                                          archived: true,
                                        });
                                      }),
                                  },
                                  {
                                    label: t.merge,
                                    action: () => {
                                      setMerge(row);
                                      setDestination("");
                                      setImpact(undefined);
                                      setError(undefined);
                                    },
                                  },
                                ]
                              : []),
                          ]}
                        />
                      )
                    );
                  },
                },
              ]}
            />
          )}
        </FormSection>
      </Card>
      {query.data?.can_write && (
        <Card title={t.add}>
          <FormSection>
            <Input
              label={t.name}
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
            {kind === "cash" && (
              <Select
                label={t.cashKind}
                value={cashKind ?? "opex"}
                options={Object.entries(t.cashKinds).map(([value, label]) => ({
                  value,
                  label,
                }))}
                onChange={(v) => setCashKind(v as typeof cashKind)}
              />
            )}
            <Button
              disabled={busy || !name.trim()}
              onClick={() =>
                void run(async () => {
                  await response(
                    api.POST("/v3/dictionaries/{kind}", {
                      params: { path: { kind } },
                      body: { name, kind: cashKind },
                    }),
                  );
                  setName("");
                })
              }
            >
              {t.add}
            </Button>
          </FormSection>
        </Card>
      )}
      <Dialog
        open={!!editing}
        onOpenChange={(v) => {
          if (!v && !busy) setEditing(undefined);
        }}
        title={t.rename}
        description={t.dictionaryNames[kind]}
      >
        <FormSection>
          <Failure error={error} />
          <Input
            label={t.name}
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
          />
          <Input
            label={t.order}
            type="number"
            min={0}
            max={100000}
            value={position}
            onChange={(e) => setPosition(e.target.value)}
          />
          <Button
            disabled={busy || !editName.trim()}
            onClick={() =>
              void run(async () => {
                await edit(editing!, {
                  version: editing!.version,
                  name: editName,
                  position: Number(position),
                });
                setEditing(undefined);
              })
            }
          >
            {t.save}
          </Button>
        </FormSection>
      </Dialog>
      <Dialog
        open={!!merge}
        onOpenChange={(v) => {
          if (!v && !busy) setMerge(undefined);
        }}
        title={t.merge}
        description={merge?.name ?? t.mergePreview}
      >
        <FormSection>
          <Failure error={error} />
          <Select
            label={t.destination}
            value={destination}
            options={[
              { value: "", label: t.destination },
              ...(query.data?.items ?? [])
                .filter((r) => r.id !== merge?.id && !r.archived)
                .map((r) => ({ value: r.id, label: r.name })),
            ]}
            onChange={(v) => {
              setDestination(v);
              setImpact(undefined);
            }}
          />
          <Button
            disabled={busy || !destination}
            onClick={() =>
              void run(async () => {
                setImpact(
                  await response(
                    api.POST(
                      "/v3/dictionaries/{kind}/{identity}/merge-preview",
                      {
                        params: { path: { kind, identity: merge!.id } },
                        body: { destination },
                      },
                    ),
                  ),
                );
              })
            }
          >
            {t.mergePreview}
          </Button>
          {impact && (
            <>
              <p>
                {t.affected}: <strong>{impact.count}</strong>
              </p>
              <Button
                variant="primary"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await response(
                      api.POST("/v3/dictionaries/{kind}/{identity}/merge", {
                        params: { path: { kind, identity: merge!.id } },
                        body: {
                          destination,
                          preview_hash: impact.preview_hash,
                        },
                      }),
                    );
                    setMerge(undefined);
                  })
                }
              >
                {t.mergeConfirm}
              </Button>
            </>
          )}
        </FormSection>
      </Dialog>
    </>
  );
}
