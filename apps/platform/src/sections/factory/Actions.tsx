import { OverviewStrip } from "../../ui/primitives";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { useRegistryTableState } from "../../ui/table-preferences";
import {
  readFilters,
  filterAddress,
  itemAddress,
  stages,
  type Filters,
  type QueueItem,
  type Stage,
} from "./queue-state";
import { adSearchCopy } from "../ads-search/copy";
import { MinusPreview } from "../ads-search/MinusPreview";
import { f3 } from "../autopilot/f3-copy";
import { queueCopy as t } from "./queue-copy";
import { useScreenParams } from "../../experience/Navigation";
import { useExperience } from "../../experience/context";
import { date } from "../../lib/format";
import { statusTone } from "../../ui/status";
import { DataTable } from "../../ui/data";
import { FilterBar } from "../../ui/FilterBar";
import { Comparison } from "../../ui/Comparison";
import { Photo } from "../products/shared";
import {
  MarketplaceTag,
  Input,
  Select,
  Checkbox,
  Avatar,
  Tooltip,
  PageHeader,
} from "../../ui/primitives";
import { useEffect, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "./request";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, EmptyState } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f } from "./copy";
import {
  marketName,
  statusName,
  attributeText,
  type Action,
  type Form,
} from "./model";

export function ActionDetail({
  id,
  canConfirm,
  actor,
  close,
  open,
}: {
  id: string;
  canConfirm: boolean;
  actor?: string;
  close: () => void;
  open: (id: string) => void;
}) {
  const client = useQueryClient();
  const [reason, setReason] = useState("");
  const query = useQuery({
    queryKey: ["platform", "factory", "action", id],
    queryFn: () =>
      result(
        api.GET("/v3/actions/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    refetchInterval: 2000,
  });
  const change = useMutation({
    mutationFn: (cancel: boolean) =>
      result(
        api.POST(
          cancel
            ? "/v3/actions/{identity}/cancel"
            : "/v3/actions/{identity}/confirm",
          {
            params: { path: { identity: id } },
            body: { version: query.data!.version, ...(reason && !cancel ? { reason } : {}) },
          },
        ),
      ),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["platform", "factory"] }),
  });
  const a = query.data;
  const form = (a?.payload.factory as { form?: Form } | undefined)?.form;
  const category = useQuery({
    queryKey: [
      "platform",
      "factory",
      "category",
      form?.provider,
      form?.category_id,
    ],
    enabled: Boolean(form?.category_id),
    queryFn: () =>
      result(
        api.GET("/v3/factory/categories/{category_id}", {
          params: {
            path: { category_id: form!.category_id },
            query: { provider: form!.provider },
          },
        }),
      ),
    staleTime: 60_000,
  });
  const minus = a?.kind === "ads_minus";
  const needsReason = minus && a?.created_by === actor;
  const before = (a?.preview.before ?? {}) as Record<string, unknown>;
  const after = (a?.preview.after ?? {}) as Record<string, unknown>;
  const card = (value: Record<string, unknown>) => {
    const v = (value.card ?? value) as Record<string, unknown>;
    const attrs = (v.characteristics ??
      v.attributes ??
      v.parameterValues ??
      []) as Record<string, unknown>[];
    const text = (entry: unknown): string => {
      if (Array.isArray(entry)) return entry.map(text).join(", ");
      if (entry && typeof entry === "object") {
        const e = entry as Record<string, unknown>;
        return text(e.value ?? e.dictionary_value_id ?? e.valueId ?? "—");
      }
      return String(entry ?? "—");
    };
    return (
      <>
        <h3>
          {String(
            v.title ??
              v.name ??
              (value.exists === false ? f.newCard : f.noData),
          )}
        </h3>
        <p>
          {String(
            v.description ??
              text(attrs.find((a) => String(a.id) === "4191")?.values) ??
              "—",
          )}
        </p>
        <details>
          <summary>{f.attributes}</summary>
          <dl>
            {attrs.map((attr, i) => {
              const key = String(attr.id ?? attr.parameterId ?? i);
              const label =
                category.data?.attributes.find((a) => a.id === key)?.name ??
                String(attr.name ?? f.attributes);
              return (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>
                    {attributeText(
                      category.data,
                      key,
                      text(attr.values ?? attr.value ?? attr.valueId),
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
          {Array.isArray(value.media) && (
            <p>
              {f.photos}: {value.media.length}
            </p>
          )}
        </details>
      </>
    );
  };
  const phrases = (value: Record<string, unknown>) => Array.isArray(value.norm_queries)
    ? value.norm_queries.filter((term): term is string => typeof term === "string") : [];
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={minus ? adSearchCopy.draft : f.diff}
      description={minus ? a?.subject : f.designer}
    >
      <QueryState query={query} />
      {a && (
        <div className="stack">
          <div><Badge tone={statusTone(a.status)}>{statusName(a.status)}</Badge></div>
          {Array.isArray(a.preview.media_links) &&
            a.preview.media_links.length > 0 && (
              <section aria-label={f.publicLinks}>
                <h3>{f.publicLinks}</h3>
                <ul>
                  {a.preview.media_links.map(
                    (link: unknown) =>
                      typeof link === "string" && (
                        <li key={link}>
                          <a
                            href={link}
                            target="_blank"
                            rel="noreferrer"
                            style={{ overflowWrap: "anywhere" }}
                          >
                            {link}
                          </a>
                        </li>
                      ),
                  )}
                </ul>
              </section>
            )}
          {minus ? <MinusPreview before={phrases(before)} after={phrases(after)} /> : <Comparison
            before={{ label: f.before, content: card(before) }}
            after={{ label: f.afterChange, content: card(after) }}
          />}
          {Array.isArray(a.preview.validation_errors) &&
            a.preview.validation_errors.map((e: unknown) => (
              <p role="alert" key={String(e)}>
                {String(e)}
              </p>
            ))}
          {a.error && <p role="alert">{a.error}</p>}
          {Array.isArray(a.preview.validation_warnings) &&
            a.preview.validation_warnings.map((warning: unknown) => (
              <p className="p10-warning" key={String(warning)}>
                {String(warning)}
              </p>
            ))}
          {a.status === "dry_run_ok" &&
            typeof a.response.reason === "string" && (
              <p role="status">{a.response.reason}</p>
            )}
          {typeof a.response.media_action_id === "string" && (
            <Button onClick={() => open(a.response.media_action_id as string)}>
              {f.mediaFollowup}
            </Button>
          )}
          {typeof a.response.media_followup_reason === "string" && (
            <p role="alert">{a.response.media_followup_reason}</p>
          )}
          {!minus && <p className="small muted">{f.moderation}</p>}
          {minus && a.status === "draft" && <p className="small muted" id="ads-minus-confirm-mode">
            {a.preview.live_execution ? adSearchCopy.minusLive : adSearchCopy.minusDryRun}
          </p>}
          {a.status === "draft" && canConfirm && needsReason && <Input label={f3.reason} value={reason}
            onChange={event => setReason(event.target.value)} />}
          {a.status === "draft" && (
            <div className="dialog-actions">
              <Button
                variant="primary"
                aria-describedby={minus ? "ads-minus-confirm-mode" : undefined}
                disabled={
                  !canConfirm ||
                  change.isPending ||
                  (needsReason && !reason.trim()) ||
                  Boolean((a.preview.validation_errors as unknown[])?.length) ||
                  a.preview.publication_blocked === true
                }
                onClick={() => change.mutate(false)}
              >
                {f.confirm}
              </Button>
              {a.can_cancel === true && <Button
                disabled={change.isPending}
                onClick={() => change.mutate(true)}
              >
                {f.cancel}
              </Button>}
            </div>
          )}
          {change.error && <p role="alert">{change.error.message}</p>}
        </div>
      )}
    </Dialog>
  );
}

export default function Actions({
  canConfirm,
  created = [],
}: {
  canConfirm: boolean;
  select: (sku: string, step?: number) => void;
  created?: Action[];
}) {
  const [id, setId] = useState<string | null>(null);
  const { state, save } = useRegistryTableState("factory.actions.1");
  useEffect(() => {
    if (state.search) save({ search: "" });
  }, [state.search, save]);
  const params = useScreenParams();
  const experience = useExperience();
  const filters = readFilters(params);
  const [search, setSearch] = useState(filters.q);
  const fromAttention = params.get("source") === "attention";
  const designOnly = params.get("design") === "true";
  const go = (href: string) => {
    if (experience) experience.go(href);
    else location.assign(href);
  };
  const change = (patch: Partial<Filters>) => go(filterAddress(params, patch));
  const query = useQuery({
    queryKey: [
      "platform",
      "factory",
      "queue",
      filters,
      fromAttention,
      designOnly,
    ],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/factory/queue", {
          params: {
            query: {
              q: filters.q,
              stage: (filters.stage as Stage) || undefined,
              provider: (filters.provider as "wb" | "ozon" | "ym") || undefined,
              assignee: filters.assignee || undefined,
              has_issues: filters.has_issues || undefined,
              only_attention: filters.only_attention || undefined,
              cursor: filters.cursor,
              limit: 25,
              source: fromAttention
                ? designOnly
                  ? "design"
                  : "attention"
                : undefined,
            },
          },
          signal,
        }),
      ),
    refetchInterval: 15_000,
  });
  const items = query.data?.items ?? [];
  const count = (extra: Record<string, unknown> = {}) => countRequest("content_queue", {
    stage: filters.stage || undefined, provider: filters.provider || undefined, assignee: filters.assignee || undefined,
    has_issues: filters.has_issues || undefined, only_attention: filters.only_attention || undefined, q: filters.q,
    source: fromAttention ? designOnly ? "design" : "attention" : undefined, ...extra,
  });
  const open = (item: QueueItem) => go(itemAddress(item));
  const missing = (reason: string) => (
    <span className="muted" title={reason}>
      —
    </span>
  );
  const dates = (value: string | null | undefined) =>
    value ? <time dateTime={value}>{date(value)}</time> : missing(t.noDate);
  const reset = () =>
    go(
      filterAddress(params, {
        stage: "",
        provider: "",
        assignee: "",
        has_issues: false,
        only_attention: false,
        q: "",
        cursor: undefined,
      }),
    );
  return (
    <div className="factory-queue stack">
      <PageHeader
        title={f.queue}
        subtitle=""
        action={
          <Button variant="primary" onClick={() => go("/factory?tab=wizard")}>
            {f.wizard}
          </Button>
        }
      />
      <OverviewStrip label="Карточки по этапам" metrics={stages.map(stage => ({
        label: t.stages[stage],
        value: <ExplainValue request={filters.stage && filters.stage !== stage ? undefined : count({ stage })}>
          {query.data?.stage_counts?.[stage] ?? "—"}
        </ExplainValue>,
      }))} />
      <SourceFreshness kinds={["content"]} providers={filters.provider ? [filters.provider] : undefined} />
      <div className="factory-queue-counts" aria-label={f.queueMarket}>
        {f.markets.map((m) => (
          <span key={m.value}>
            <MarketplaceTag market={m.value} />
            <ExplainValue request={filters.provider && filters.provider !== m.value ? undefined : count({ provider: m.value })}>
              {query.data?.provider_counts?.[m.value] ?? "—"}
            </ExplainValue>
          </span>
        ))}
      </div>
      <FilterBar
        count={
          Number(!!filters.stage) +
          Number(!!filters.provider) +
          Number(!!filters.assignee) +
          Number(filters.has_issues || filters.only_attention)
        }
        search={
          <form
            className="factory-queue-search"
            onSubmit={(event) => {
              event.preventDefault();
              change({ q: search });
            }}
          >
            <Input
              label={t.productSearch}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <Button type="submit">{t.find}</Button>
          </form>
        }
        actions={
          <label className="factory-queue-check">
            <Checkbox
              label={t.onlyIssues}
              checked={filters.has_issues || filters.only_attention}
              onChange={(value) => change({ has_issues: value, only_attention: false })}
            />
            <span>{t.onlyIssues}</span>
          </label>
        }
      >
        <Select
          label={f.stage}
          value={filters.stage || "all"}
          onChange={(value) => change({ stage: value === "all" ? "" : value })}
          options={[
            { value: "all", label: f.allStages },
            ...stages.map((value) => ({ value, label: t.stages[value] })),
          ]}
        />
        <Select
          label={f.queueMarket}
          value={filters.provider || "all"}
          onChange={(value) =>
            change({ provider: value === "all" ? "" : value })
          }
          options={[{ value: "all", label: f.allMarkets }, ...f.markets]}
        />
        <Select
          label={f.assignee}
          value={filters.assignee || "all"}
          onChange={(value) =>
            change({ assignee: value === "all" ? "" : value })
          }
          options={[
            { value: "all", label: t.allAssignees },
            { value: "unassigned", label: f.unassigned },
            ...(query.data?.assignees ?? []).map((a) => ({
              value: a.id,
              label: a.name,
            })),
          ]}
        />
      </FilterBar>
      <QueryState query={query} />
      {query.data && !items.length && (
        <EmptyState
          title={t.empty}
          reason={query.data.reason ?? t.reason}
          action={<Button onClick={reset}>{t.reset}</Button>}
        />
      )}
      {items.length > 0 && (
        <DataTable defaultVisible={ids => ids.slice(0, 6)} tableId="factory.actions.1"
          caption={f.queue}
          data={items}
          onOpen={open}
          actions={(item) => [
            { id: "open", label: f.open, run: () => open(item) },
            ...(item.task_id
              ? [
                  {
                    id: "task",
                    label: f.task,
                    run: () =>
                      go(`/tasks/${encodeURIComponent(item.task_id!)}`),
                  },
                ]
              : []),
            ...(item.action_id && item.stage === "confirmation" && canConfirm
              ? [
                  {
                    id: "confirm",
                    label: f.confirm,
                    run: () => setId(item.action_id!),
                  },
                ]
              : []),
          ]}
          columns={[
            {
              id: "photo",
              header: t.photo,
              cell: ({ row: { original: item } }) => (
                <Photo
                  product={{
                    name: item.title,
                    photo_url: item.photo_url ?? null,
                  }}
                />
              ),
            },
            {
              id: "product",
              header: f.product,
              cell: ({ row: { original: item } }) => (
                <div className="factory-queue-title">
                  <strong><AttentionLabel signal={item.attention} compact /> {item.title}</strong>
                  <span className="small muted">
                    {item.sku_code ?? missing(t.noCode)}
                  </span>
                  {item.provider && <small className="muted">
                    {item.action_id ? item.stage === "status" ? t.actionResult : t.actionDraft
                      : t.marketplaceReference(item.id.split(":").at(-1) ?? "")}
                  </small>}
                </div>
              ),
            },
            {
              accessorKey: "provider",
              header: f.queueMarket,
              cell: ({ row }) =>
                row.original.provider ? (
                  <MarketplaceTag market={row.original.provider} />
                ) : (
                  missing(f.noData)
                ),
            },
            {
              accessorKey: "stage",
              header: f.stage,
              cell: ({ row }) => (
                <Badge tone={statusTone(row.original.status)}>
                  {t.stages[row.original.stage]}
                </Badge>
              ),
            },
            {
              id: "issues",
              header: t.issues,
              cell: ({ row: { original: item } }) => (
                <div className="factory-queue-issues">
                  {(item.issues ?? []).slice(0, 2).map((issue, index) => (
                    <Tooltip key={index} text={issue.text}>
                      <span title={issue.text}>
                        <Badge
                          tone={
                            issue.severity === "error"
                              ? "danger"
                              : issue.severity === "warning"
                                ? "warning"
                                : "neutral"
                          }
                        >
                          {issue.text}
                        </Badge>
                      </span>
                    </Tooltip>
                  ))}
                  {(item.issues?.length ?? 0) > 2 && (
                    <Tooltip
                      text={item
                        .issues!.slice(2)
                        .map((issue) => issue.text)
                        .join("; ")}
                    >
                      <span tabIndex={0}>
                        <Badge>+{item.issues!.length - 2}</Badge>
                      </span>
                    </Tooltip>
                  )}
                  {!item.issues?.length && missing(t.noIssues)}
                </div>
              ),
            },
            {
              id: "assignee",
              header: f.assignee,
              cell: ({ row: { original: item } }) =>
                item.assignee_name ? (
                  <span className="factory-queue-assignee">
                    <Avatar name={item.assignee_name} />
                    <span>{item.assignee_name}</span>
                  </span>
                ) : item.assignee_id ? (
                  missing(t.noAssignee)
                ) : (
                  <span className="muted">{f.unassigned}</span>
                ),
            },
            {
              accessorKey: "due_at",
              header: t.due,
              cell: ({ row }) => dates(row.original.due_at),
            },
            {
              accessorKey: "updated_at",
              header: t.updated,
              cell: ({ row }) => dates(row.original.updated_at),
            },
          ]}
        />
      )}
      {query.data && (
        <div className="row">
          <span className="small muted">
            {t.total} <ExplainValue request={count()}>{query.data.total}</ExplainValue>
          </span>
          <Button
            disabled={!filters.cursor}
            onClick={() => change({ cursor: undefined })}
          >
            {t.first}
          </Button>
          <Button
            disabled={!query.data.next_cursor}
            onClick={() =>
              change({ cursor: query.data!.next_cursor ?? undefined })
            }
          >
            {t.next}
          </Button>
        </div>
      )}
      {created.map((a) => (
        <Button key={a.id} onClick={() => setId(a.id)}>
          {marketName(a.provider)} · {f.open}
        </Button>
      ))}
      {id && (
        <ActionDetail
          id={id}
          canConfirm={canConfirm}
          close={() => setId(null)}
          open={setId}
        />
      )}
    </div>
  );
}
