import { SourceFreshness } from "../../explain/SourceFreshness";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useScreenParams } from "../../experience/Navigation";
import { BlockMenu } from "../../ui/BlockMenu";
import PeriodPicker from "../../ui/PeriodPicker";
import { TableRows } from "../../ui/TableRows";
import { Toolbar, MarketplaceTag } from "../../ui/primitives";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { system } from "../../i18n/system";
import { FilterBar } from "../../ui/FilterBar";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { MessageSquare, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result, type Me, type Prefs } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  FilterChip,
  Input,
  PageHeader,
  Select,
} from "../../ui/primitives";
import { Dialog, Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { date } from "../../lib/format";
import { f } from "./copy";
import {
  defaults,
  deadlineLabel,
  marketName,
  queryFilters,
  readyReplies,
  statusName,
  type Created,
  type Filters,
  type Item,
  type Reply,
  type Template,
} from "./model";
import { useDraftQueue, type QueueEntry } from "./queue";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import Insights from "./Insights";
import Templates from "./Templates";
import "./feedback.css";

export default function Feedback({
  me,
  update,
}: {
  me: Me;
  update: (v: Partial<Prefs>) => void;
}) {
  const client = useQueryClient();
  const screenParams = useScreenParams();
  const linkedProvider = screenParams.get("provider");
  const linkedProduct = screenParams.get("product");
  const linkedKind = screenParams.get("kind");
  const filters: Filters = { ...defaults, ...me.prefs.feedback,
    ...(screenParams.get("unanswered") === "true" ? { unanswered: true } : {}),
    ...(linkedKind === "question" || linkedKind === "review" ? { kind: linkedKind } : {}),
    ...(linkedProvider === "wb" || linkedProvider === "ozon" || linkedProvider === "ym" ? { provider: linkedProvider } : {}),
    ...(linkedProduct ? { product: linkedProduct, since: null, until: null } : {}),
  };
  const [tab, setTab] = useState(() => screenParams.get("tab") || "feed");
  const [selected, setSelected] = useState<Item[]>([]);
  const [inspected, setInspected] = useState<Item | null>(null);
  const [replies, setReplies] = useState<Record<string, Reply>>({});
  const [prepared, setPrepared] = useState<Created | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const canWrite = me.permissions.includes("reviews.write");
  const linkedId = screenParams.get("selected");
  const linked = useQuery({
    queryKey: ["platform", "feedback", "linked", linkedId],
    enabled: !!linkedId,
    queryFn: () =>
      result(
        api.GET("/v3/interaction/feedback/{identity}", {
          params: { path: { identity: linkedId! } },
        }),
      ),
  });
  useEffect(() => {
    if (linked.data) setInspected(linked.data);
  }, [linked.data]);
  const canConfirm =
    me.permissions.includes("mp_actions.write") &&
    effectiveRoles(me).some((r) => ["head", "admin", "marketplace_manager"].includes(r));
  const putReply = (item: Item, reply: Reply) =>
    setReplies((old) => ({ ...old, [item.id]: reply }));
  const queue = useDraftQueue(putReply);
  const [onlyAttention, setOnlyAttention] = useState(false);
  const feed = useInfiniteQuery({
    queryKey: ["platform", "feedback", "feed", filters, onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/feedback", {
          params: {
            query: { ...queryFilters(filters), only_attention: onlyAttention, limit: 100, cursor: pageParam },
          },
          signal,
        }),
      ),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 30_000,
  });
  const rows = useMemo(
    () => feed.data?.pages.flatMap((p) => p.items) ?? [],
    [feed.data],
  );
  const templates = useQuery({
    queryKey: ["platform", "feedback", "templates"],
    queryFn: () => result(api.GET("/v3/feedback/templates")),
  });
  function change(v: Partial<Filters>) {
    setSelected([]);
    setInspected(null);
    update({ feedback: { ...filters, ...v } });
  }
  const prepare = useMutation({
    mutationFn: async (items: Item[]) => {
      if (!readyReplies(items, replies)) throw new Error(f.staleDraft);
      const created = await result(
        api.POST("/v3/feedback/send", {
          body: {
            items: items.map((item) => ({
              id: item.id,
              version: item.version,
              text: replies[item.id].text.trim(),
              confirmed: true as const,
            })),
          },
        }),
      );
      setPrepared(created);
      setInspected(null);
      setPreviewOpen(true);
      await client.invalidateQueries({
        queryKey: ["platform", "feedback", "actions"],
      });
    },
    onError: (e) =>
      toast.error(
        e instanceof ApiError && e.status === 409 ? f.conflict : f.failed,
      ),
  });
  const nextUnanswered = () => {
    const current = rows.findIndex((row) => row.id === inspected?.id);
    const remaining = [
      ...rows.slice(current + 1), ...rows.slice(0, Math.max(0, current)),
    ];
    setInspected(remaining.find((row) => !row.answered) ?? null);
  };
  const selectedReady = readyReplies(selected, replies);
  return (
    <BlockMenu kind="table">
      <ScreenLayout page={`feedback:${tab}`} className="stack p11-feedback">
      <PageHeader title={f.title} subtitle={f.subtitle} />
      {linkedId && (
        <QueryState query={linked} />
      )}
      <Tabs
        value={tab}
        onChange={setTab}
        label={f.view}
        items={[
          { value: "feed", label: f.feed },
          { value: "insights", label: f.insights },
          { value: "templates", label: f.templates },
        ]}
      />
      {tab === "insights" ? (
        <Insights me={me} />
      ) : tab === "templates" ? (
        <Templates canWrite={canWrite} />
      ) : (
        <>
          <FilterBar
              search={
                <Input
                  label={f.product}
                  placeholder={f.product}
              maxLength={128}
              value={filters.product}
              onChange={(e) => change({ product: e.target.value })}
                />
              }
              count={
                Object.entries(filters).filter(
                  ([key, value]) => value && value !== "all" && key !== "product",
                ).length
              }
            >
              <PeriodPicker
              mode="date" label={f.since}
              value={filters.since ?? ""}
              max={filters.until ?? undefined}
              onChange={(value) => change({ since: value || null })}
            />
<PeriodPicker
              mode="date" label={f.until}
              value={filters.until ?? ""}
              min={filters.since ?? undefined}
              onChange={(value) => change({ until: value || null })}
            />
            <Select
              label={f.market}
              value={filters.provider}
              onChange={(provider) =>
                change({ provider: provider as Filters["provider"] })
              }
              options={f.markets}
            />
            <Select
              label={f.kind}
              value={filters.kind}
              onChange={(kind) => change({ kind: kind as Filters["kind"] })}
              options={[
                { value: "all", label: f.all },
                { value: "review", label: f.review },
                { value: "question", label: f.question },
              ]}
            />
            <Select
              label={f.rating}
              value={filters.rating}
              onChange={(rating) =>
                change({ rating: rating as Filters["rating"] })
              }
              options={[
                { value: "all", label: f.rating },
                ...[5, 4, 3, 2, 1].map((v) => ({
                  value: String(v),
                  label: `${v} ★`,
                })),
              ]}
            />
            <FilterChip
              active={filters.unanswered}
              onClick={() => change({ unanswered: !filters.unanswered })}
            >
              {f.unanswered}
            </FilterChip>
            <Select
              label={f.deadline}
              value={filters.deadline}
              onChange={(deadline) =>
                change({ deadline: deadline as Filters["deadline"] })
              }
              options={[
                { value: "all", label: f.deadline },
                { value: "overdue", label: f.overdue },
                { value: "pending", label: f.pending },
              ]}
            />



          </FilterBar>

          {!canWrite && <p className="section-note">{f.readonly}</p>}
            {canWrite && (
            <Toolbar>
              <Button
                busy={queue.running}
                disabled={
                  queue.running ||
                  !rows.some((r) => r.kind === "review" && !r.answered)
                }
                onClick={() => void queue.start(
                    rows
                      .filter((r) => r.kind === "review" && !r.answered)
                      .slice(0, 50),
                  )
                }
              >
                {f.aiUnanswered(
                  Math.min(
                    50,
                    rows.filter((r) => r.kind === "review" && !r.answered)
                      .length,
                  ),
                )}
              </Button>
              <Checkbox
                label={f.selectAll}
                showLabel
                checked={
                  rows.some((r) => !r.answered) &&
                  rows
                    .filter((r) => !r.answered)
                    .every((r) => selected.some((s) => s.id === r.id))
                }
                onChange={(v) =>
                  setSelected(
                    v ? rows.filter((r) => !r.answered).slice(0, 100) : [],
                  )
                }
              />
              <span role="status">
                {f.selected}: {selected.length} / 100
              </span>
              <Button
                variant="ghost"
                disabled={!selected.length}
                onClick={() => setSelected([])}
              >
                {f.clear}
              </Button>
              <Button
                icon={<Sparkles size={16} />}
                  busy={queue.running}
                  disabled={
                    !selected.length || selected.length > 50 || queue.running
                  }
                  onClick={() => void queue.start(selected.slice(0, 50))}
              >
                {f.aiBatch}
              </Button>
              <Button
                disabled={!canConfirm || !selectedReady || prepare.isPending}
                onClick={() => prepare.mutate(selected)}
              >
                {f.prepareBatch}
              </Button>
              {!selectedReady && selected.length > 0 && (
                <small className="muted">{f.reviewFirst}</small>
              )}
            </Toolbar>
          )}
          {queue.entries.length > 0 && (
              <ScreenBlock
                id="details"
                title={blockTitle(f.queue, layoutCopy.details)}
              >
                <Card
              title={f.queue}
              aside={
                queue.running && (
                  <Button variant="ghost" onClick={queue.stop}>
                    {f.stop}
                  </Button>
                )
              }
            >
              <p className="muted small">{f.queueHint}</p>
              {queue.running && (
                <AiProgress
                  phase={queue.entries.some((e) => e.status === "running") ? "running" : "queued"}
                  since={queue.startedAt}
                  label={u22.ai.drafts(
                    queue.entries.filter((e) => ["done", "ready", "failed", "cancelled"].includes(e.status) || (e.job && e.job.status === "done")).length,
                    queue.entries.length,
                  )}
                  expected={u22.ai.typical}
                  onStop={queue.stop}
                />
              )}
              <ul className="live-list">
                {queue.entries.map((e) => (
                  <li key={e.item.id}>
                    <button onClick={() => setInspected(e.item)}>
                      {e.item.name}
                    </button>
                    {["queued", "running", "starting", "waiting"].includes(e.status) ? (
                      <AiProgress compact phase={e.status === "running" ? "running" : "queued"} label={statusName(e.status)} />
                    ) : (
                      <span role="status">{statusName(e.status)}</span>
                    )}
                    {e.error && <small role="alert">{e.error}</small>}
                  </li>
                ))}
              </ul>
            </Card>
              </ScreenBlock>
            )}
          <QueryState query={feed} />
          <AttentionFilter count={feed.data?.pages[0]?.attention_total} only={onlyAttention}
            onChange={(only) => { setSelected([]); setOnlyAttention(only); }} />
          <SourceFreshness kinds={["feedback"]} providers={filters.provider === "all" ? undefined : [filters.provider]} />
          {!feed.isPending &&
            !feed.isError &&
            (rows.length ? (
                <ScreenBlock id="registry" title={layoutCopy.registry}>
                  <Feed
                canTask={me.permissions.includes("tasks.write")}
                rows={rows}
                selected={selected}
                canWrite={canWrite}
                toggle={(item, v) =>
                  setSelected((old) =>
                    v
                      ? [
                              ...old.filter((r) => r.id !== item.id),
                              item,
                            ].slice(0, 100)
                          : old.filter((r) => r.id !== item.id),
                  )
                }
                open={setInspected}
              />
                  {feed.hasNextPage && (
                    <div className="p11-feed-more">
                      <Button
                        variant="ghost"
                        disabled={feed.isFetchingNextPage}
                        onClick={() => void feed.fetchNextPage()}
                      >
                        {f.more}
                      </Button>
                    </div>
                  )}
                </ScreenBlock>
              ) : (
              <EmptyState
                title={f.empty}
                reason={feed.data?.pages[0]?.reason ?? f.emptyHint}
              />
            ))}

          {canConfirm && (
            <Actions
              feedback={rows}
              preview={(created) => {
                setPrepared(created);
                setPreviewOpen(true);
              }}
            />
          )}
        </>
      )}
      <Inspector
        open={Boolean(inspected)}
        onOpenChange={(v) => {
          if (!v) setInspected(null);
        }}
        title={
          inspected
            ? `${inspected.kind === "review" ? f.review : f.question} · ${marketName(inspected.provider)}`
            : f.open
        }
      >
        {inspected && (
            <Button variant="ghost" onClick={nextUnanswered}>
              {system.nextUnanswered}
            </Button>
          )}
          {inspected && (
          <ReplyEditor
            key={inspected.id}
            item={inspected}
            reply={replies[inspected.id]}
            templates={templates.data?.items ?? []}
            canWrite={canWrite}
            canSend={canConfirm}
            progress={queue.entries.find((e) => e.item.id === inspected.id)}
            busy={queue.running || prepare.isPending}
            edit={(v) => putReply(inspected, v)}
            generate={() => void queue.start([inspected])}
            send={() => prepare.mutate([inspected])}
          />
        )}
      </Inspector>
      {prepared && (
        <ActionPreview
          key={`${prepared.items[0]?.id}:${prepared.items[0]?.version}`}
          created={prepared}
          open={previewOpen}
          close={() => setPreviewOpen(false)}
          canConfirm={canConfirm}
        />
      )}
      </ScreenLayout>
    </BlockMenu>
  );
}

function Feed({
  rows,
  selected,
  toggle,
  open,
  canWrite,
  canTask,
}: {
  rows: Item[];
  selected: Item[];
  toggle: (item: Item, v: boolean) => void;
  open: (item: Item) => void;
  canWrite: boolean;
  canTask: boolean;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 148,
    overscan: 4,
    getItemKey: (i) => rows[i].id,
  });
  return (
    <div
      ref={scroll}
      className="p11-feed"
      role="region"
      aria-label={f.feed}
      tabIndex={0}
    >
      <div
        className="p11-virtual"
        role="list"
        style={{ height: virtual.getTotalSize() }}
      >
        {virtual.getVirtualItems().map((v) => {
          const item = rows[v.index];
          return (
            <ContextMenu
              key={item.id}
              label={item.name}
              actions={objectActions({
                open: () => open(item),
                preview: () => open(item),
                edit: canWrite && !item.answered ? () => open(item) : undefined,
                code: item.id,
                href: `/feedback?selected=${encodeURIComponent(item.id)}`,
                task: canTask
                  ? () =>
                      requestObjectTask({
                        title: item.name,
                        href: `/feedback?selected=${encodeURIComponent(item.id)}`,
                        sku: item.sku_id ?? undefined,
                      })
                  : undefined,
              })}
            >
              <div
                role="listitem"
                className="p11-row"
                data-interaction-row
                data-index={v.index}
                ref={virtual.measureElement}
                key={item.id}
                style={{ transform: `translateY(${v.start}px)` }}
              >
                <div className="p11-row-top">
                  <ContextMenuButton />
                  {canWrite && !item.answered && (
                    <Checkbox
                      label={`${f.select}: ${item.name}`}
                      checked={selected.some((s) => s.id === item.id)}
                      onChange={(checked) => toggle(item, checked)}
                    />
                  )}
                  <MarketplaceTag market={item.provider} />
                  <span className="small">
                    {item.kind === "review" ? f.review : f.question}
                  </span>
                  <span
                    title={
                      item.rating == null
                        ? f.noRating
                        : `${f.rating}: ${item.rating}`
                    }
                    className="p11-rating"
                  >
                    {item.rating == null
                      ? f.unknown
                      : `${"★".repeat(item.rating)}${"☆".repeat(5 - item.rating)}`}
                  </span>
                  <time className="muted small" dateTime={item.created_at}>
                    {date(item.created_at)}
                  </time>
                  <ExplainValue request={countRequest("feedback", { record_id: item.id })} attention={item.attention}>
                    {item.answered ? f.statuses.answered : f.unanswered}
                  </ExplainValue>
                </div>
                <div className="p11-row-content">
                  <Photo item={item} />
                  <div className="p11-row-body">
                    <button className="p11-product" onClick={() => open(item)}>
                      {item.name}
                    </button>
                    <p
                      className="p11-excerpt"
                      title={item.text || f.noText}>
                      {item.text || f.unknown}
                    </p>
                    <div className="row-between">
                      <Button
                        variant="ghost"
                        size="compact"
                        onClick={() => open(item)}
                      >
                        {f.open}
                      </Button>
                      {!item.answered && item.deadline && (
                        <small
                          title={
                            item.deadline
                              ? date(item.deadline)
                              : f.deadlineMissing
                          }
                        >
                          {f.deadline}: {deadlineLabel(item)}
                        </small>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            </ContextMenu>
          );
        })}
      </div>
    </div>
  );
}
function Photo({ item }: { item: Item }) {
  const [failed, setFailed] = useState(false);
  return item.photo_url && !failed ? (
    <img
      className="p11-photo"
      src={item.photo_url}
      alt=""
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  ) : (
    <span className="p11-photo p11-photo-empty" title={f.photoMissing}>
      <MessageSquare size={20} aria-hidden="true" />
    </span>
  );
}
function ReplyEditor({
  item,
  reply,
  edit,
  templates,
  canWrite,
  canSend,
  generate,
  send,
  busy,
  progress,
}: {
  item: Item;
  reply?: Reply;
  edit: (v: Reply) => void;
  templates: Template[];
  canWrite: boolean;
  canSend: boolean;
  generate: () => void;
  send: () => void;
  busy: boolean;
  progress?: QueueEntry;
}) {
  const [template, setTemplate] = useState("none");
  const latest = useQuery({
    queryKey: ["platform", "feedback", "latest", item.id],
    enabled: canWrite,
    queryFn: () =>
      result(
        api.GET("/v3/feedback/{identity}/draft", {
          params: { path: { identity: item.id } },
        }),
      ),
  });
  const value: Reply = reply ?? {
    text: "",
    reviewed: false,
    version: item.version,
    missing: [],
  };
  const previous = latest.data?.job;
  return (
    <div className="stack p11-reply">
      <strong>{item.name}</strong>
      {item.sku_id && (
        <Button asChild variant="ghost">
          <a href={`/products/${encodeURIComponent(item.sku_id)}`}>
            {system.product}
          </a>
        </Button>
      )}
      <small className="muted">
        {date(item.created_at)} · {item.rating ?? f.unknown} ★
      </small>
      <Excerpt key={item.id} text={item.text || f.noText} expand={f.expand} collapse={f.collapse} />
      {item.answer && (
        <Card title={f.answer}>
          <p>{item.answer}</p>
        </Card>
      )}
      {canWrite && !item.answered ? (
        <>
          <Button
            icon={<Sparkles size={16} />}
            busy={!!progress && ["queued", "running", "starting", "waiting"].includes(progress.status)}
            disabled={busy}
            onClick={generate}
          >
            {f.ai}
          </Button>
          {progress && (
            ["queued", "running", "starting", "waiting", "failed"].includes(progress.status) ? (
              <AiProgress
                phase={progress.status === "failed" ? "error" : progress.status === "running" ? "running" : "queued"}
                label={progress.status === "failed" ? undefined : `${f.ai}: ${statusName(progress.status)}`}
                error={progress.error}
                onRetry={generate}
                expected={u22.ai.typical}
              />
            ) : (
              <p role="status">
                {f.ai}: {statusName(progress.status)}
                {progress.error && <span> · {progress.error}</span>}
              </p>
            )
          )}
          {previous && (
            <div className="small">
              <span>
                {f.ai}: {statusName(previous.status)}
              </span>
              {previous.error && <p role="alert">{previous.error}</p>}
              {previous.status === "done" &&
                typeof previous.result?.text === "string" && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      edit({
                        ...value,
                        text: String(previous.result!.text),
                        reviewed: false,
                        missing: Array.isArray(previous.result?.missing)
                          ? previous.result.missing.filter(
                              (v): v is string => typeof v === "string",
                            )
                          : [],
                      })
                    }
                  >
                    {f.ready}
                  </Button>
                )}
            </div>
          )}
          <Select
            label={f.insert}
            value={template}
            onChange={(code) => {
              setTemplate(code);
              const entry = templates.find((t) => t.code === code);
              if (entry)
                edit({
                  ...value,
                  text: entry.text,
                  reviewed: false,
                  missing: [],
                });
            }}
            options={[
              { value: "none", label: f.noTemplate },
              ...templates
                .filter((t) => t.active)
                .map((t) => ({ value: t.code, label: t.title })),
            ]}
          />
          <small className="muted">{f.replace}</small>
          <label className="field">
            <span>{f.reply}</span>
            <textarea
              aria-label={f.reply}
              aria-describedby={`reply-check-hint-${item.id}`}
              rows={7}
              maxLength={5000}
              value={value.text}
              onChange={(e) =>
                edit({ ...value, text: e.target.value, reviewed: false })
              }
            />
          </label>
          {value.missing.length > 0 && (
            <p role="status">
              {f.missing}: {value.missing.join("; ")}
            </p>
          )}
          <p id={`reply-check-hint-${item.id}`} className="muted small">{f.human} Сверьте вариант товара и детали обращения, если начали с шаблона.</p>
          <label className="p11-check">
            <Checkbox
              label={f.reviewed}
              checked={value.reviewed}
              onChange={(reviewed) => edit({ ...value, reviewed })}
            />
            {f.reviewed}
          </label>
          <Button
            disabled={
              !canSend || busy || !readyReplies([item], { [item.id]: value })
            }
            onClick={send}
          >
            {f.prepare}
          </Button>
        </>
      ) : (
        <p className="muted">
          {item.answered ? f.statuses.answered : f.readonly}
        </p>
      )}
    </div>
  );
}
function ActionPreview({
  created,
  open,
  close,
  canConfirm,
}: {
  created: Created;
  open: boolean;
  close: () => void;
  canConfirm: boolean;
}) {
  const client = useQueryClient();
  const [confirmed, setConfirmed] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const mutation = useMutation({
    mutationFn: async (cancel: boolean) => {
      if (cancel) {
        for (const a of created.items)
          await result(
            api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: a.id } },
              body: { version: a.version },
            }),
          );
        setCancelled(true);
      } else {
        if (created.batch_id)
          await result(
            api.POST("/v3/actions/batches/{batch_id}/confirm", {
              params: { path: { batch_id: created.batch_id } },
              body: {
                versions: Object.fromEntries(
                  created.items.map((a) => [a.id, a.version]),
                ),
              },
            }),
          );
        else {
          const a = created.items[0];
          await result(
            api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: a.id } },
              body: { version: a.version },
            }),
          );
        }
        setConfirmed(true);
      }
      await client.invalidateQueries({
        queryKey: ["platform", "feedback", "actions"],
      });
    },
    onError: (e) =>
      toast.error(
        e instanceof ApiError && e.status === 409 ? f.conflict : f.failed,
      ),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={created.batch_id ? f.previewBatch : f.preview}
      description={f.previewHint}
    >
      <div
        className="stack p11-preview"
        tabIndex={0}
        role="region"
        aria-label={f.preview}
      >
        {created.items.map((a) => (
          <Card key={a.id} title={`${marketName(a.provider)} · ${a.kind === "question_answer" ? f.question : f.review}`}
          >
            <dl>
              <dt>{f.before}</dt>
              <dd>
                {String(
                  (a.payload.before as { text?: string } | undefined)?.text ||
                    f.noAnswer,
                )}
              </dd>
              <dt>{f.after}</dt>
              <dd>{String(a.payload.text ?? f.noData)}</dd>
            </dl>
          </Card>
        ))}
      </div>
      {mutation.error && <p role="alert">{f.conflict}</p>}
      {confirmed ? (
        <p role="status">{f.statuses.confirmed}</p>
      ) : cancelled ? (
        <p role="status">{f.statuses.cancelled}</p>
      ) : (
        <Toolbar>
          <Button
            disabled={!canConfirm || mutation.isPending}
            onClick={() => mutation.mutate(false)}
          >
            {created.batch_id ? f.confirmBatch : f.confirm}
          </Button>
          {created.items.length > 0 && created.items.every(row => row.can_cancel === true) && <Button
            variant="ghost"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(true)}
          >
            {f.cancel}
          </Button>}
        </Toolbar>
      )}
    </Dialog>
  );
}
function Actions({ preview,
  feedback,
}: { preview: (created: Created) => void; feedback: Item[];
}) {
  const resume = useMutation({
    mutationFn: async (action: Created["items"][number]) => {
      if (action.batch_id) {
        const page = await result(
          api.GET("/v3/actions", {
            params: { query: { batch_id: action.batch_id, limit: 100 } },
          }),
        );
        preview({ items: page.items, batch_id: action.batch_id });
      } else
        preview({
          items: [
            await result(
              api.GET("/v3/actions/{identity}", {
                params: { path: { identity: action.id } },
              }),
            ),
          ],
          batch_id: null,
        });
    },
    onError: () => toast.error(f.failed),
  });
  const actions = useQuery({
    queryKey: ["platform", "feedback", "actions"],
    queryFn: async () => {
      const pages = await Promise.all(
        ["review_reply", "question_answer"].map((kind) =>
          result(
            api.GET("/v3/actions", {
              params: {
                query: {
                  kind: kind as "review_reply" | "question_answer",
                  limit: 20,
                },
              },
            }),
          ),
        ),
      );
      return pages
        .flatMap((p) => p.items)
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
    },
    refetchInterval: (q) =>
      q.state.data?.some((a) => ["confirmed", "running"].includes(a.status))
        ? 2000
        : false,
  });
  return (
    <Card
      title={f.actionJournal}
      aside={
        <Button variant="ghost" onClick={() => void actions.refetch()}>
          {f.refreshActions}
        </Button>
      }
    >
      <QueryState query={actions} />
      {actions.data ? (() => {
          const headings = [
              f.actionProduct,
              f.market,
              f.status,
              f.date,
              system.actions,
            ];
            const rows = actions.data.map((a) => {
            const item = feedback.find(
                (item) => item.provider === a.provider && item.source_id === a.subject,
              );
              const name = item?.name || (a.kind === "question_answer" ? f.question : f.review);
            return (
                <ContextTableRow key={a.id} label={name}
                  actions={objectActions({
                    open:
                      a.status === "draft" ? () => resume.mutate(a) : undefined,
                  })}
                >
                  <td>
                    {item?.sku_id ? (
                      <a href={`/products/${encodeURIComponent(item.sku_id)}`}>
                        {name}
                      </a>
                    ) : (
                      name
                    )}
                  </td>
                  <td>
                    <MarketplaceTag market={a.provider} />
                  </td>
                  <td>
                    <Badge
                      tone={
                        a.status === "failed" || a.status === "verify_failed" ? "danger" : a.status === "done" || a.status === "dry_run_ok" ? "success" : "neutral"
                      }
                    >
                      {a.status === "dry_run_ok" ? f.dryRun : statusName(a.status)}
                    </Badge>
                    {a.error && <small>{a.error}</small>}
                  </td>
                  <td>{date(a.created_at)}</td>
                </ContextTableRow>
              );
            });
          return (
              <TableRows emptyState={<p className="muted">{f.noData}</p>} tableId="feedback.action-journal" caption={f.actionJournal}
                headings={headings}
              >
                {rows}
              </TableRows>
            );
          })() : !actions.isPending && <p className="muted">{f.noData}</p>}
    </Card>
  );
}
import { Excerpt } from "../../ui/Excerpt";
