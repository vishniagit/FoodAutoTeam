import {
  AIAvailabilityNotice,
  useAIAvailability,
} from "../../ui/AIAvailability";
import { DryRunBanner } from "../../ui/DataWarning";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useScreenParams } from "../../experience/Navigation";
import { BlockMenu } from "../../ui/BlockMenu";
import PeriodPicker from "../../ui/PeriodPicker";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { system } from "../../i18n/system";
import { FilterBar } from "../../ui/FilterBar";
import { useEffect, useMemo, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result, type Me, type Prefs } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  FilterChip,
  Input,
  PageHeader,
  Select,
} from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { f } from "./copy";
import {
  defaults,
  sortedFeed,
  acceptGenerated,
  marketName,
  queryFilters,
  readyReplies,
  statusName,
  type Created,
  type Filters,
  type Item,
  type Reply,
} from "./model";
import { useDraftQueue } from "./queue";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import Insights from "./Insights";
import Templates from "./Templates";
import "./feedback.css";
import { Feed, FeedSummary } from "./FeedbackFeed";
import { ReplyEditor } from "./FeedbackReply";
import { ActionPreview, Actions } from "./FeedbackActions";

export default function Feedback({
  me,
  update,
}: {
  me: Me;
  update: (v: Partial<Prefs>) => void;
}) {
  const client = useQueryClient();
  const phone = usePhoneLayout();
  const [bulk, setBulk] = useState(false);
  const screenParams = useScreenParams();
  const linkedProvider = screenParams.get("provider");
  const linkedProduct = screenParams.get("product");
  const linkedKind = screenParams.get("kind");
  const filters: Filters = {
    ...defaults,
    ...me.prefs.feedback,
    ...(screenParams.get("unanswered") === "true" ? { unanswered: true } : {}),
    ...(linkedKind === "question" || linkedKind === "review"
      ? { kind: linkedKind }
      : {}),
    ...(linkedProvider === "wb" ||
    linkedProvider === "ozon" ||
    linkedProvider === "ym"
      ? { provider: linkedProvider }
      : {}),
    ...(linkedProduct
      ? { product: linkedProduct, since: null, until: null }
      : {}),
  };
  const [tab, setTab] = useState(() => screenParams.get("tab") || "feed");
  const [search, setSearch] = useState("");
  const [order, setOrder] = useState("open");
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
    effectiveRoles(me).some((r) =>
      ["head", "admin", "marketplace_manager"].includes(r),
    );
  const putReply = (item: Item, reply: Reply) =>
    setReplies((old) => ({ ...old, [item.id]: reply }));
  // An AI job can finish while a manager is writing. Leave their text intact;
  // the generated alternative remains explicitly available in ReplyEditor.
  const queue = useDraftQueue((item, reply) =>
    setReplies((old) => acceptGenerated(old, item, reply)),
  );
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const [onlyAttention, setOnlyAttention] = useState(false);
  const feed = useInfiniteQuery({
    queryKey: ["platform", "feedback", "feed", filters, onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/feedback", {
          params: {
            query: {
              ...queryFilters(filters),
              only_attention: onlyAttention,
              limit: 100,
              cursor: pageParam,
            },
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
    setSearch("");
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
      ...rows.slice(current + 1),
      ...rows.slice(0, Math.max(0, current)),
    ];
    setInspected(remaining.find((row) => !row.answered) ?? null);
  };
  const selectedReady =
    readyReplies(selected, replies) &&
    selected.every((item) =>
      rows.some(
        (row) =>
          row.id === item.id && row.version === item.version && !row.answered,
      ),
    );
  const visible = useMemo(
    () => sortedFeed(rows, search, order),
    [rows, search, order],
  );
  const unanswered = visible.filter((row) => !row.answered).slice(0, 100);
  const withoutDraft = selected.filter(
    (row) => !replies[row.id]?.text || replies[row.id].version !== row.version,
  );
  const review = useAIAvailability(
    "review_reply",
    f.aiReview,
    canWrite &&
      tab === "feed" &&
      withoutDraft.slice(0, 50).some((item) => item.kind !== "question"),
  );
  const question = useAIAvailability(
    "question_answer",
    f.aiQuestion,
    canWrite &&
      tab === "feed" &&
      withoutDraft.slice(0, 50).some((item) => item.kind === "question"),
  );
  const batchAvailable = !review.show && !question.show;
  const canTask = me.permissions.includes("tasks.write");
  function editor(item: Item, inline: boolean, next?: () => void) {
    return (
      <ReplyEditor
        key={item.id}
        rows={inline ? rows : undefined}
        now={now}
        next={next}
        canTask={canTask}
        liveWrites={me.live_writes}
        item={item}
        reply={replies[item.id]}
        templates={templates.data?.items ?? []}
        canWrite={canWrite}
        canSend={canConfirm}
        progress={queue.entries.find((e) => e.item.id === item.id)}
        busy={queue.running || prepare.isPending}
        edit={(v) => putReply(item, v)}
        generate={() => void queue.start([item])}
        send={() => prepare.mutate([item])}
      />
    );
  }
  return (
    <BlockMenu kind="table">
      <ScreenLayout page={`feedback:${tab}`} className="stack p11-feedback">
        <PageHeader
          title={phone && tab === "feed" ? "Отзывы" : f.title}
          subtitle={tab === "feed" ? "" : f.subtitle}
        />
        {linkedId && <QueryState query={linked} />}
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
            {rows.length ? (
              <FeedSummary rows={rows} now={now} liveWrites={me.live_writes} />
            ) : (
              <DryRunBanner liveWrites={me.live_writes} />
            )}
            <FilterBar
              actions={
                <FilterChip
                  active={filters.unanswered}
                  onClick={() => change({ unanswered: !filters.unanswered })}
                >
                  {f.unanswered}
                </FilterChip>
              }
              count={
                Object.entries(filters).filter(
                  ([key, value]) =>
                    value && value !== "all" && key !== "unanswered",
                ).length
              }
            >
              <PeriodPicker
                mode="date"
                label={f.since}
                value={filters.since ?? ""}
                max={filters.until ?? undefined}
                onChange={(value) => change({ since: value || null })}
              />
              <PeriodPicker
                mode="date"
                label={f.until}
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
              <Input
                label={f.product}
                placeholder={f.product}
                maxLength={128}
                value={filters.product}
                onChange={(e) => change({ product: e.target.value })}
              />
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

            <AIAvailabilityNotice availability={review} />
            <AIAvailabilityNotice availability={question} />
            {!canWrite && <p className="section-note">{f.readonly}</p>}
            <div className="p11-tools">
              {canWrite && phone && (
                <button
                  className="p11-bulk-toggle"
                  aria-expanded={bulk}
                  onClick={() => setBulk(!bulk)}
                >
                  {bulk
                    ? "Скрыть выбор"
                    : selected.length
                      ? `Выбрано ${selected.length}`
                      : "Выбрать несколько"}
                </button>
              )}
              {(!!feed.data?.pages[0]?.attention_total || onlyAttention) && (
                <details className="p11-focus-options">
                  <summary>
                    {onlyAttention
                      ? "Только важные"
                      : `Требуют внимания · ${feed.data?.pages[0]?.attention_total}`}
                  </summary>
                  <AttentionFilter
                    count={feed.data?.pages[0]?.attention_total}
                    only={onlyAttention}
                    onChange={(only) => {
                      setSelected([]);
                      setOnlyAttention(only);
                    }}
                  />
                </details>
              )}
              {canWrite && (!phone || bulk) && (
                <>
                  <Checkbox
                    label={
                      search.trim()
                        ? "Выбрать найденные без ответа"
                        : f.selectAll
                    }
                    disabled={!unanswered.length}
                    showLabel
                    checked={
                      unanswered.length > 0 &&
                      unanswered.every((row) =>
                        selected.some((item) => item.id === row.id),
                      )
                    }
                    onChange={(v) => setSelected(v ? unanswered : [])}
                  />
                  <details className="p11-limits">
                    <summary>Порядок работы и лимиты</summary>
                    <ol className="p11-workflow">
                      <li>{f.selectStep}</li>
                      <li>{f.prepareStep}</li>
                      <li>{f.reviewStep}</li>
                    </ol>
                    <p>
                      {f.batchLimit} {f.wbRules}{" "}
                      <a
                        className="p11-help-link"
                        href="/help?section=feedback#feedback-feed"
                      >
                        {f.wbHelp}
                      </a>
                    </p>
                  </details>
                  {selected.length > 0 && (
                    <>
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
                          !withoutDraft.length ||
                          queue.running ||
                          !batchAvailable
                        }
                        title={!selected.length ? f.needSelection : undefined}
                        onClick={() =>
                          void queue.start(withoutDraft.slice(0, 50))
                        }
                      >
                        {f.aiBatch}
                      </Button>
                      <Button
                        disabled={
                          !canConfirm || !selectedReady || prepare.isPending
                        }
                        title={
                          !canConfirm
                            ? f.needConfirmation
                            : !selected.length
                              ? f.needSelection
                              : !selectedReady
                                ? f.reviewFirst
                                : undefined
                        }
                        onClick={() => prepare.mutate(selected)}
                      >
                        {f.prepareBatch}
                      </Button>
                      {!selectedReady && selected.length > 0 && (
                        <small className="muted">{f.reviewFirst}</small>
                      )}
                    </>
                  )}
                </>
              )}
            </div>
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
                      phase={
                        queue.entries.some((e) => e.status === "running")
                          ? "running"
                          : "queued"
                      }
                      since={queue.startedAt}
                      label={u22.ai.drafts(
                        queue.entries.filter(
                          (e) =>
                            ["done", "ready", "failed", "cancelled"].includes(
                              e.status,
                            ) ||
                            (e.job && e.job.status === "done"),
                        ).length,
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
                        {["queued", "running", "starting", "waiting"].includes(
                          e.status,
                        ) ? (
                          <AiProgress
                            compact
                            phase={
                              e.status === "running" ? "running" : "queued"
                            }
                            label={statusName(e.status)}
                          />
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
            <SourceFreshness
              kinds={["feedback"]}
              providers={
                filters.provider === "all" ? undefined : [filters.provider]
              }
            />
            {!feed.isPending &&
              !feed.isError &&
              (rows.length ? (
                <ScreenBlock id="registry" title={layoutCopy.registry}>
                  <Feed
                    canTask={canTask}
                    visible={visible}
                    search={search}
                    order={order}
                    setOrder={setOrder}
                    setSearch={(value) => {
                      setSelected([]);
                      setSearch(value);
                    }}
                    now={now}
                    replies={replies}
                    detail={(item, next) => editor(item, true, next)}
                    more={
                      feed.hasNextPage && (
                        <Button
                          variant="ghost"
                          busy={feed.isFetchingNextPage}
                          onClick={() => void feed.fetchNextPage()}
                        >
                          {f.more}
                        </Button>
                      )
                    }
                    rows={rows}
                    selected={selected}
                    canWrite={canWrite}
                    toggle={(item, v) => {
                      if (v && phone) setBulk(true);
                      setSelected((old) =>
                        v
                          ? [
                              ...old.filter((r) => r.id !== item.id),
                              item,
                            ].slice(0, 100)
                          : old.filter((r) => r.id !== item.id),
                      );
                    }}
                    open={setInspected}
                  />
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
          {inspected && editor(inspected, false)}
        </Inspector>
        {prepared && (
          <ActionPreview
            key={`${prepared.items[0]?.id}:${prepared.items[0]?.version}`}
            created={prepared}
            liveWrites={me.live_writes}
            open={previewOpen}
            close={() => setPreviewOpen(false)}
            canConfirm={canConfirm}
          />
        )}
      </ScreenLayout>
    </BlockMenu>
  );
}
