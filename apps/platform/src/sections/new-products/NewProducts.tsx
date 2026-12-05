import UnitCalculator from "./UnitCalculator";
import { FilterBar } from "../../ui/FilterBar";
import { IdeaLaunch } from "./committee/Launch";
import { IdeaMarketResearch } from "./MarketResearch";
import { SupplierIdeas, SupplierResearch } from "./SupplierResearch";
import { ir23 } from "../../i18n/ir23";
import { FieldHelp } from "../../help/FieldHelp";
import { effectiveRoles } from "../../shell/model";
import { TransitionBoard } from "../../experience/TransitionBoard";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { ak12 } from "../../i18n/ak12";
import Admission from "./committee/Admission";
import Committee from "./committee/Committee";
import { useScreenParams, useScreenState } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import Research from "./Research";
import { mobileCopy } from "../../i18n/mobile";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight, Plus } from "lucide-react";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { State as QueryState, result } from "./request";
import {
  Badge,
  Button,
  Card,
  PageHeader,
  EmptyState,
  Input,
  Kpi,
  Select,
} from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { DataTable } from "../../ui/data";
import { money } from "../../lib/format";
import Workbench from "./Workbench";
import Forms, { key, RecordAction, type Mode } from "./forms";
import { t } from "./copy";
import {
  proposedTransition,
  pendingIdeas,
  transitionTargets,
  type Item,
  type Row,
  rows,
  record,
  str,
  status,
  dateValue,
  safeLink,
} from "./model";
import "./new-products.css";
import { pp3 } from "../../i18n/pp3";
import { SupplierResearchSample, SupplierResearchSampleList } from "./SupplierResearchSamples";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";

export default function NewProducts(props: { me: Me; go: (path: string) => void }) {
  const params = new URLSearchParams(location.search);
  const sample = params.get("researchSample");
  const canReadSamples = props.me.permissions.includes("supplier_research.manage") ||
    (props.me.permissions.includes("supplier_research.finance") && props.me.permissions.includes("finance.read"));
  if (sample) return <SupplierResearchSample key={sample} identity={sample} />;
  if (!props.me.permissions.includes("ideas.read") && canReadSamples && params.get("tab") === "samples") {
    return <div className="stack pp3-samples"><PageHeader level={2} title={pp3.samples} subtitle="" /><SupplierResearchSampleList /></div>;
  }
  if (!props.me.permissions.includes("ideas.read") && props.me.permissions.includes("supplier_research.read")) {
    return <SupplierIdeas key={location.search} me={props.me} />;
  }
  return <NewProductsWorkspace {...props} />;
}

function NewProductsWorkspace({
  me,
  go,
}: {
  me: Me;
  go: (path: string) => void;
}) {
  const canIdeas = me.permissions.includes("ideas.read");
  const canCommittee = me.permissions.includes("committee.read");
  const params = useScreenParams();
  const [selectedTab, setTab] = useScreenState(
      "tab",
      (params) => params.get("tab") || "funnel",
    ),
    [view, setView] = useState("board"),
    [search, setSearch] = useState(""),
    [stage, setStage] = useState("all"),
    [offset, setOffset] = useState(0);
  const tab = (!canIdeas && canCommittee) || params.get("tab") === "committee" ? "committee" : selectedTab;
  const [selected, setSelected] = useState<Item | null>(null),
    [form, setForm] = useState<Mode | null>(null);
  const page = useQuery({
    queryKey: [...key, search, stage, offset],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/new-products", {
          signal,
          params: {
            query: {
              q: search,
              stage: stage === "all" ? undefined : stage,
              offset,
              limit: 50,
            },
          },
        }),
      ),
    enabled: canIdeas && tab === "funnel",
    staleTime: 60_000,
  });
  const data = page.data;
  const linkedId = new URLSearchParams(location.search).get("selected");
  const linkedKind = new URLSearchParams(location.search).get("kind");
  const linked = useQuery({
    queryKey: [...key, "linked", linkedKind, linkedId],
    enabled: canIdeas && !!linkedId && ["idea", "dossier"].includes(linkedKind ?? ""),
    queryFn: () =>
      result(
        api.GET("/v3/new-products/{kind}/{identity}", {
          params: {
            path: {
              kind: linkedKind as "idea" | "dossier",
              identity: linkedId!,
            },
          },
        }),
      ),
  });
  useEffect(() => {
    if (linked.data && tab !== "committee") setSelected(linked.data.item);
  }, [linked.data, tab]);
  const objectMenu = (item: Item) =>
    objectActions({
      open: () => setSelected(item),
      preview: () => setSelected(item),
      edit: me.permissions.includes("ideas.write")
        ? () => setSelected(item)
        : undefined,
      href: `/new-products?kind=${item.kind}&selected=${encodeURIComponent(item.id)}`,
      code: item.id,
      task: me.permissions.includes("tasks.write")
        ? () =>
            requestObjectTask({
              title: item.title,
              href: `/new-products?kind=${item.kind}&selected=${encodeURIComponent(item.id)}`,
            })
        : undefined,
    });
  const columns: ColumnDef<Item>[] = [
    {
      accessorKey: "title",
      header: t.name,
      cell: ({ row }) => (
        <button className="np-name" onClick={() => setSelected(row.original)}>
          {row.original.title}
        </button>
      ),
    },
    {
      accessorKey: "stage",
      header: t.stage,
      cell: ({ row }) => status(row.original.stage),
    },
    {
      accessorKey: "owner",
      header: t.owner,
      cell: ({ row }) => <Missing value={row.original.owner} />,
    },
    {
      accessorKey: "due_on",
      header: t.due,
      cell: ({ row }) => dateValue(row.original.due_on),
    },
  ];
  const records = (
    <ScreenLayout page="new-products">
      <FilterBar count={Number(stage !== "all")} search={<Input
            label={t.search}
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
            }}
          />}>
          <Select
            label={t.stage}
            value={stage}
            onChange={(v) => {
              setStage(v);
              setOffset(0);
            }}
            options={[
              { value: "all", label: t.all },
              ...(data?.stages ?? []).map((s) => ({
                value: s.key,
                label: s.label,
              })),
            ]}
          />

        <Select
          label={t.view}
          value={view}
          onChange={setView}
          options={[
            { value: "board", label: t.board },
            { value: "table", label: t.table },
          ]}
        />
      </FilterBar>
      <QueryState
        pending={page.isPending}
        error={page.error}
        retry={() => void page.refetch()}
      />
      {data && (
        <>
          <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
            <div className="kpi-grid">
              <Kpi label={t.total} value={data.total} hint={t.duplicate} />
              <Kpi
                label={t.decision}
                value={pendingIdeas(data.stages)}
                hint={t.actionHint}
              />
              {me.permissions.includes("development.read") && <Kpi label={t.developmentApproval}
                value={data.stages.find(stage => stage.key === "approval")?.count ?? 0} />}
              <Kpi
                label={t.launchCount}
                hint={t.launchCountHint}
                value={
                  data.stages.find((s) => s.key === "launched")?.count ?? 0
                }
              />
            </div>
          </ScreenBlock>
          <p className="np-idea-path"><strong>{t.ideaPath}</strong> · {t.pathSteps} <small>{t.pathHint}</small></p>
          {!data.items.length ? (
            <EmptyState title={t.empty} reason={data.reason ?? t.emptyReason} />
          ) : view === "table" ? (
            <ScreenBlock id="table" title={t.funnel}>
              <Card title={t.funnel}>
                <DataTable defaultVisible={ids => ids.slice(0, 6)} tableId="new-products.new-products.1"
                  caption={t.funnel}
                  data={data.items}
                  columns={columns}
                  onOpen={setSelected}
                  actions={objectMenu}
                />
              </Card>
            </ScreenBlock>
          ) : (
            <ScreenBlock id="registry" title={t.funnel}>
              <TransitionBoard
                className="np-board"
                columnClassName="np-column"
                columns={data.stages
                  .filter((s) =>
                    stage !== "all"
                      ? s.key === stage
                      : s.count > 0 ||
                        ["draft", "committee", "approved", "brief", "rejected"].includes(
                          s.key,
                        ),
                  )
                  .map((s) => ({
                    value: s.key,
                    label: s.key === "approval" ? t.developmentApproval : s.label,
                    count: s.count,
                  }))}
                items={data.items}
                id={(item) => `${item.kind}:${item.id}`}
                status={(item) => item.stage}
                title={(item) => item.title}
                render={(item) => (
                  <ContextMenu label={item.title} actions={objectMenu(item)}>
                    <div className="np-tile" data-interaction-row>
                      <button
                        className="text-link"
                        data-action="open"
                        onClick={() => setSelected(item)}
                      >
                        <strong>{item.title}</strong>
                      </button>
                      <ContextMenuButton />
                      <span className="muted">
                        {item.owner || mobileCopy.noOwner}
                      </span>
                      {item.due_on && <span>{dateValue(item.due_on)}</span>}
                      <small>
                        {item.kind === "idea" ? t.ideaLabel : t.dossierLabel}
                      </small>
                    </div>
                  </ContextMenu>
                )}
                movement={{
                  label: t.moveStage, hint: t.moveHint,
                  targets: (item) => transitionTargets(item, me.permissions.includes("ideas.write"),
                    effectiveRoles(me).some(role => role === "head" || role === "admin")),
                }}
                move={async (item, target) => {
                  if (!transitionTargets(item, me.permissions.includes("ideas.write"),
                    effectiveRoles(me).some(role => role === "head" || role === "admin")).includes(target))
                    return t.canMoveTo(status(target));
                  if (item.committee_managed) {
                    setSelected(item);
                    return null;
                  }
                  const detail = await result(
                    api.GET("/v3/new-products/{kind}/{identity}", {
                      params: { path: { kind: item.kind, identity: item.id } },
                    }),
                  );
                  const action = proposedTransition(
                    item.kind,
                    target,
                    detail.actions,
                    detail.data.next_stage,
                    detail.data.blocker,
                  );
                  if (!action || !detail.actions.includes(action))
                    return str(detail.data.blocker, t.canMoveTo(status(target)));
                  setSelected(item);
                  return null;
                }}
              />
            </ScreenBlock>
          )}
          {data.total > 0 && <div className="row np-wrap">
            <Button
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - 50))}
            >
              {t.previous}
            </Button>
            <span className="muted">
              {data.items.length ? offset + 1 : 0}–{offset + data.items.length}{" "}
              / {data.total}
            </span>
            <Button
              disabled={!data.has_more}
              onClick={() => setOffset(offset + 50)}
            >
              {t.next}
            </Button>
          </div>}
        </>
      )}
    </ScreenLayout>
  );
  return (
    <div className="stack dashboard-gap np-root" data-p13a>
      <h2 className="sr-only">{t.title}</h2>
      {tab !== "committee" && <div className="row-between np-wrap u22-np-head">
        {me.permissions.includes("ideas.write") && (
          <div className="u22-np-actions">
            <div className="row np-wrap">
              <Button variant="primary" icon={<Plus size={16} />} onClick={() => setForm("idea")}>
                {t.create}
              </Button>
              <Button onClick={() => setForm("dossier")}>{t.dossier}</Button>
              <FieldHelp title={t.dossier} text={t.dossierHelp} />
            </div>
          </div>
        )}
        {me.permissions.includes("design.read") && (
          <Button asChild><a href="/editor?tab=packaging">{t.packagingLink}</a></Button>
        )}
      </div>}
      <Tabs
        label={t.title}
        value={tab}
        onChange={(v) => {
          if (v === "committee" || params.get("tab") === "committee") {
            setSelected(null);
            go(`/new-products?tab=${v}`);
          }
          setTab(v);
          setOffset(0);
        }}
        items={[
          ...(canIdeas ? [{ value: "funnel", label: t.funnel, content: records },
          {
            value: "research",
            label: t.research,
            content:
              tab === "research" ? (
                <div className="stack">
                  {me.permissions.includes("finance.read") && <UnitCalculator />}
                  <Research me={me} open={setSelected} newIdea={() => setForm("idea")} />
                </div>
              ) : undefined,
          },
          {
            value: "samples",
            label: t.samples,
            content:
              tab === "samples" ? (
                <>
                  {(me.permissions.includes("supplier_research.manage") ||
                    (me.permissions.includes("supplier_research.finance") && me.permissions.includes("finance.read"))) &&
                    <SupplierResearchSampleList />}
                  <Workbench key="samples" tab="samples" me={me} go={go} />
                </>
              ) : undefined,
          },
          {
            value: "launch",
            label: t.launch,
            content:
              tab === "launch" ? (
                <Workbench key="launch" tab="launch" me={me} go={go} />
              ) : undefined,
          }] : []),
          ...(canCommittee ? [{ value: "committee", label: ak12.tab, content: tab === "committee" ? <Committee go={go} canReadIdeas={canIdeas} /> : undefined }] : []),
        ]}
      />
      <Inspector
        open={!!selected}
        onOpenChange={(v) => {
          if (!v) setSelected(null);
        }}
        title={selected?.title ?? t.title}
      >
        {selected && (
          <Details
            key={`${selected.kind}:${selected.id}`}
            item={selected}
            me={me}
            go={(path) => {
              setSelected(null);
              go(path);
            }}
          />
        )}
      </Inspector>
      {form && <Forms mode={form} close={() => setForm(null)} onCreated={setSelected} />}
    </div>
  );
}
function Details({
  item,
  me,
  go,
}: {
  item: Item;
  me: Me;
  go: (path: string) => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...key, "detail", item.kind, item.id],
    queryFn: () =>
      result(
        api.GET("/v3/new-products/{kind}/{identity}", {
          params: { path: { kind: item.kind, identity: item.id } },
        }),
      ),
  });
  const d = query.data;
  const [form, setForm] = useState<Mode | null>(null),
    [reason, setReason] = useState(""),
    [action, setAction] = useState("");
  const [recordAction, setRecordAction] = useState<{
    row: Row;
    kind: "sample" | "rfq" | "launch";
    action: string;
  } | null>(null);
  const mutation = useMutation({
    mutationFn: () =>
      item.kind === "idea"
        ? result(
            api.PATCH("/v3/new-products/ideas/{identity}", {
              params: { path: { identity: item.id } },
              body: {
                version: d!.item.version,
                action: action as "submit" | "approve" | "reject",
                reason,
              },
            }),
          )
        : result(
            api.POST("/v3/new-products/dossiers/{identity}/actions", {
              params: { path: { identity: item.id } },
              body: {
                version: d!.item.version,
                action: action as "advance" | "reconsider",
                note: reason,
              },
            }),
          ),
    onSuccess: async () => {
      setAction("");
      setReason("");
      await Promise.all([
        client.invalidateQueries({ queryKey: key }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  const allowed = (p: string) => me.permissions.includes(p);
  const content = (
    <div className="stack np-details">
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {d && (
        <>
          <div className="row np-wrap">
            <Badge>{status(d.item.stage)}</Badge>
            {d.item.owner && <span>{d.item.owner}</span>}
            <span>{dateValue(d.item.due_on)}</span>
          </div>
          <Card title={t.concept}>
            <p>{str(d.data.concept ?? d.data.specification)}</p>
            <p className="muted">
              {t.source}:{" "}
              {safeLink(d.source) ? (
                <a href={safeLink(d.source)} target="_blank" rel="noreferrer">
                  {d.source}
                </a>
              ) : (
                d.source
              )}
            </p>
            {d.data.score != null && (
              <p>
                {t.score}: {str(d.data.score)}
              </p>
            )}
            {Boolean(d.data.blocker) && (
              <p role="status">{str(d.data.blocker)}</p>
            )}
            {item.kind === "idea" && (Boolean(d.data.category) || Boolean(d.data.audience)) && (
              <p className="muted">
                {[d.data.category ? `${ir23.category}: ${str(d.data.category)}` : "", d.data.audience ? `${ir23.audience}: ${str(d.data.audience)}` : ""]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            )}
          </Card>
          {item.kind === "idea" && me.permissions.includes("committee.read") && <Admission ideaId={item.id} />}
          {item.kind === "idea" && <>
            {allowed("finance.read") && <UnitCalculator key={item.id} canSave={allowed("ideas.write")} idea={{
              id: item.id, category: str(d.data.category, ""), price: str(d.data.price, ""),
              cost: str(d.data.cost, ""), target: str(d.data.min_margin_pct, ""),
            }} />}
            <IdeaMarketResearch ideaId={item.id} me={me} />
            <SupplierResearch ideaId={item.id} me={me}
              linkedRun={new URLSearchParams(location.search).get("supplierRun")} />
          </>}
          {item.kind === "dossier" && allowed("ideas.write") && (
            <div className="row np-wrap">
              <Button onClick={() => setForm("edit")}>{t.edit}</Button>
              {["economics", "approval", "production", "receipt"].includes(
                d.item.stage,
              ) && <Button onClick={() => setForm("basis")}>{t.basis}</Button>}
              {d.item.stage === "production" && (
                <>
                  <Button onClick={() => setForm("schedule")}>
                    {t.schedule}
                  </Button>
                  <Button onClick={() => setForm("batch")}>{t.batch}</Button>
                </>
              )}
              {(allowed("finance.read") || allowed("suppliers.write")) && (
                <Button onClick={() => setForm("economy")}>
                  {t.addEconomy}
                </Button>
              )}
            </div>
          )}
          {!!d.actions.length && (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                mutation.mutate();
              }}
            >
              <Input
                label={t.reason}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                minLength={3}
                required
              />
              <div className="row np-wrap">
                {d.actions.map((a) => (
                  <Button
                    key={a}
                    type="submit"
                    disabled={mutation.isPending || reason.trim().length < 3}
                    onClick={() => setAction(a)}
                  >
                    {t.actions[a]}
                  </Button>
                ))}
              </div>
              <QueryState
                pending={false}
                error={mutation.error}
                retry={() => mutation.reset()}
              />
            </form>
          )}
          {item.kind === "dossier" &&
            d.item.sku_id &&
            me.permissions.includes("design.read") && (
              <Button asChild><a href={`/editor?tab=packaging&sku=${encodeURIComponent(d.item.sku_id)}`}>{t.packagingLink}</a></Button>
            )}
          <Card title={t.history}>
            {d.history.length ? (
              <ol className="np-history">
                {d.history.map((h, i) => (
                  <li key={i}>
                    <strong>
                      {t.actions[str(h.action)] ?? status(h.stage ?? h.action)}
                    </strong>
                    <span>
                      {dateValue(h.at)} · {str(h.actor)}
                    </span>
                    <p>{str(h.reason ?? h.note, "")}</p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted">{t.noHistory}</p>
            )}
          </Card>
          <Card title={t.samples}>
            <p className="muted">{d.related_reason}</p>
            {allowed("samples.write") && d.item.sku_id && (
              <Button onClick={() => setForm("sample")}>{t.newSample}</Button>
            )}
            {d.samples.map((s) => (
              <div className="np-record" key={str(s.id)}>
                <strong>
                  {str(s.supplier_name)} · {status(s.status)}
                </strong>
                <span>
                  {dateValue(s.due_on)} · {str(s.tracking)}
                </span>
                {rows(record(s.evaluation).scores).map((v, i) => (
                  <span key={i}>
                    {str(v.criterion)}: {str(v.score)} · {str(v.comment)}
                  </span>
                ))}
                <div className="row np-wrap">
                  {allowed("samples.write") &&
                    s.can_work === true &&
                    (s.status === "requested"
                      ? ["shipped"]
                      : s.status === "shipped"
                        ? ["received"]
                        : s.status === "received"
                          ? ["evaluate"]
                          : []
                    ).map((a) => (
                      <Button
                        key={a}
                        onClick={() =>
                          setRecordAction({ row: s, kind: "sample", action: a })
                        }
                      >
                        {t.actions[a] ?? t.evaluate}
                      </Button>
                    ))}
                  {allowed("samples.write") &&
                    s.can_decide === true &&
                    s.status === "evaluated" &&
                    ["accepted", "rejected"].map((a) => (
                      <Button
                        key={a}
                        onClick={() =>
                          setRecordAction({ row: s, kind: "sample", action: a })
                        }
                      >
                        {t.actions[a]}
                      </Button>
                    ))}
                </div>
              </div>
            ))}
            {!d.samples.length && <p className="muted">{t.none}</p>}
          </Card>
          <Card title={t.supplier}>
            <div className="row np-wrap">
              {allowed("suppliers.write") && d.item.sku_id && (
                <>
                  <Button onClick={() => setForm("rfq")}>{t.newRFQ}</Button>
                  <Button onClick={() => setForm("quote")}>{t.newQuote}</Button>
                </>
              )}
            </div>
            {d.suppliers.map((s) => (
              <p key={str(s.id)}>
                {str(s.name)} · {str(s.country)} · {status(s.status)}
              </p>
            ))}
            <h3>{t.rfqs}</h3>
            {d.rfqs.map((r) => (
              <div className="np-record" key={str(r.id)}>
                <strong>
                  {str(record(record(r.source_snapshot).supplier).name)} ·{" "}
                  {status(r.status)}
                </strong>
                <p>{str(r.conditions)}</p>
                <small>{dateValue(r.deadline_at)}</small>
                <div className="row np-wrap">
                  {allowed("suppliers.write") &&
                    !["closed", "cancelled"].includes(str(r.status)) &&
                    (r.status === "draft"
                      ? ["outgoing", "cancel"]
                      : ["incoming", "close", "cancel"]
                    ).map((a) => (
                      <Button
                        key={a}
                        onClick={() =>
                          setRecordAction({ row: r, kind: "rfq", action: a })
                        }
                      >
                        {t.actions[a]}
                      </Button>
                    ))}
                </div>
              </div>
            ))}
            <h3>{t.quotes}</h3>
            {d.quotes.map((r) => (
              <p key={str(r.id)}>
                {str(d.suppliers.find((s) => s.id === r.supplier_id)?.name)} ·{" "}
                {r.currency === "RUB"
                  ? money(Number(r.unit_price))
                  : `${str(r.unit_price)} ${str(r.currency)}`}{" "}
                · {str(r.source)}
              </p>
            ))}
            {!d.suppliers.length && !d.rfqs.length && !d.quotes.length && (
              <p className="muted">{t.none}</p>
            )}
          </Card>
          <Card title={t.checks}>
            {d.checks.length ? (
              d.checks.map((c) => (
                <div className="np-record" key={c.key}>
                  <div className="row-between np-wrap">
                    <strong>{c.label}</strong>
                    <Badge tone={c.ok ? "success" : "neutral"}>
                      {c.ok ? t.ready : c.ok === null ? t.noData : t.notReady}
                    </Badge>
                  </div>
                  <small>{c.reason}</small>
                  {c.href && (
                    <Button onClick={() => go(c.href!)}>
                      {c.key === "content" ? t.factory : t.open}
                      <ArrowRight size={14} />
                    </Button>
                  )}
                </div>
              ))
            ) : (
              <p className="muted">{t.sampleHint}</p>
            )}
            {item.kind === "idea" &&
              d.item.stage === "approved" &&
              allowed("catalog.write") &&
              !d.launches.length && (
                <Button onClick={() => setForm("launch")}>{t.newLaunch}</Button>
              )}
            {d.launches.map((r) => (
              <div className="np-record" key={str(r.id)}>
                <strong>
                  {str(r.internal_code)} · {status(r.status)}
                </strong>
                {allowed("catalog.write") &&
                  (r.status === "pending"
                    ? ["approve", "reject"]
                    : r.status === "approved"
                      ? ["create_draft"]
                      : []
                  ).map((a) => (
                    <Button
                      key={a}
                      onClick={() =>
                        setRecordAction({ row: r, kind: "launch", action: a })
                      }
                    >
                      {t.actions[a]}
                    </Button>
                  ))}
              </div>
            ))}
          </Card>
          {form && (
            <Forms
              key={form}
              mode={form}
              detail={d}
              close={() => setForm(null)}
            />
          )}{" "}
          {recordAction && (
            <RecordAction
              {...recordAction}
              done={() => setRecordAction(null)}
            />
          )}
        </>
      )}
    </div>
  );
  return item.kind === "idea" && d?.item.stage === "approved" && allowed("committee.read")
    ? <IdeaLaunch ideaId={item.id} go={go}>{content}</IdeaLaunch>
    : content;
}
function Missing({ value }: { value: unknown }) {
  return value == null || value === "" ? (
    <span title={t.noData}>{t.missing}</span>
  ) : (
    <>{str(value)}</>
  );
}
