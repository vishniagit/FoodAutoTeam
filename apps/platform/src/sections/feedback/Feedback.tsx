import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { DryRunBanner } from "../../ui/DataWarning";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useScreenParams } from "../../experience/Navigation";
import { BlockMenu } from "../../ui/BlockMenu";
import PeriodPicker from "../../ui/PeriodPicker";
import { Toolbar } from "../../ui/primitives";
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
import { Button, Card, Checkbox, EmptyState, FilterChip, Input, PageHeader, Select } from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { f } from "./copy";
import { defaults, marketName, queryFilters, readyReplies, statusName, type Created, type Filters, type Item, type Reply } from "./model";
import { useDraftQueue } from "./queue";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import Insights from "./Insights";
import Templates from "./Templates";
import "./feedback.css";
import { Feed } from "./FeedbackFeed";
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
  const unanswered = rows.filter(row => !row.answered).slice(0, 100);
  const withoutDraft = selected.filter(row => !replies[row.id]?.text || replies[row.id].version !== row.version);
  const review = useAIAvailability("review_reply", f.aiReview,
    canWrite && tab === "feed" && withoutDraft.slice(0, 50).some((item) => item.kind !== "question"));
  const question = useAIAvailability("question_answer", f.aiQuestion,
    canWrite && tab === "feed" && withoutDraft.slice(0, 50).some((item) => item.kind === "question"));
  const batchAvailable = !review.show && !question.show;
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
          <DryRunBanner liveWrites={me.live_writes} />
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

          {canWrite && <div className="stack">
            <ul className="stack p11-workflow" role="list">
              <li>{f.selectStep}</li>
              <li>{f.prepareStep}</li>
              <li>{f.reviewStep}</li>
            </ul>
            <p className="muted">{f.batchLimit} {f.wbRules} <a className="p11-help-link" href="/help?section=feedback#feedback-feed">{f.wbHelp}</a></p>
          </div>}
          <AIAvailabilityNotice availability={review} />
          <AIAvailabilityNotice availability={question} />
          {!canWrite && <p className="section-note">{f.readonly}</p>}
            {canWrite && (
            <Toolbar>
              <Checkbox
                label={f.selectAll}
                showLabel
                checked={
                  unanswered.length > 0 &&
                  unanswered.every(row => selected.some(item => item.id === row.id))
                }
                onChange={(v) =>
                  setSelected(
                    v ? unanswered : [],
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
                    !withoutDraft.length || queue.running || !batchAvailable
                  }
                  title={!selected.length ? f.needSelection : undefined}
                  onClick={() => void queue.start(withoutDraft.slice(0, 50))}
              >
                {f.aiBatch}
              </Button>
              <Button
                disabled={!canConfirm || !selectedReady || prepare.isPending}
                title={!canConfirm ? f.needConfirmation : !selected.length ? f.needSelection : !selectedReady ? f.reviewFirst : undefined}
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
