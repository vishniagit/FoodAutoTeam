import { attentionQueue } from "./queue-view";
import { statusTone } from "../../ui/status";
import { DataTable } from "../../ui/data";
import { FilterBar } from "../../ui/FilterBar";
import { Photo } from "../products/shared";
import { MarketplaceTag, Input, Select } from "../../ui/primitives";
import { system } from "../../i18n/system";
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "./request";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, EmptyState } from "../../ui/primitives";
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
  close,
  open,
}: {
  id: string;
  canConfirm: boolean;
  close: () => void;
  open: (id: string) => void;
}) {
  const client = useQueryClient();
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
            body: { version: query.data!.version },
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
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={f.diff}
      description={f.designer}
    >
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {a && (
        <div className="stack">
          <Badge tone={statusTone(a.status)}>{statusName(a.status)}</Badge>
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
          <div className="p10-diff">
            <section>
              <h3>{f.before}</h3>
              {card(before)}
            </section>
            <section>
              <h3>{f.after}</h3>
              {card(after)}
            </section>
          </div>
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
          <p className="small muted">{f.moderation}</p>
          {a.status === "draft" && (
            <div className="inline">
              <Button
                variant="primary"
                disabled={
                  !canConfirm ||
                  change.isPending ||
                  Boolean((a.preview.validation_errors as unknown[])?.length) ||
                  a.preview.publication_blocked === true
                }
                onClick={() => change.mutate(false)}
              >
                {f.confirm}
              </Button>
              <Button
                disabled={change.isPending}
                onClick={() => change.mutate(true)}
              >
                {f.cancel}
              </Button>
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
  select,
  created = [],
}: {
  canConfirm: boolean;
  select: (sku: string, step?: number) => void;
  created?: Action[];
}) {
  const [id, setId] = useState<string | null>(() =>
    new URLSearchParams(location.search).get("action"),
  );
  const query = useQuery({
    queryKey: ["platform", "factory", "queue"],
    queryFn: () => result(api.GET("/v3/factory/queue")),
    refetchInterval: 5000,
  });
  const params = new URLSearchParams(location.search);
  const fromAttention = params.get("source") === "attention";
  const designOnly = params.get("design") === "true";
  const day = useQuery({queryKey:["platform","factory","attention-queue"],enabled:fromAttention,
    queryFn:()=>result(api.GET("/v3/myday")),staleTime:30000});
  const queueItems = fromAttention ? attentionQueue(day.data?.content_queue ?? [], query.data?.items ?? [], designOnly) : query.data?.items ?? [];
  const [stage, setStage] = useState("all"), [provider, setProvider] = useState("all"), [search, setSearch] = useState("");
  const products = useQuery({queryKey: ["platform", "factory", "queue-products"], queryFn: () => result(api.GET("/v3/factory/products", {params: {query: {limit: 100}}}))});
  const tasks = useQuery({queryKey: ["platform", "tasks", "factory-assignees"], queryFn: () => result(api.GET("/v3/tasks", {params: {query: {limit: 200}}}))});
  const items = queueItems.filter(item => (stage === "all" || item.stage === stage) && (provider === "all" || item.provider === provider) && item.title.toLocaleLowerCase("ru").includes(search.toLocaleLowerCase("ru")));
  const open = (item: (typeof items)[number]) => {
    if (item.sku_id && ["content", "photos", "validation"].includes(item.stage)) select(item.sku_id, item.stage === "photos" ? 2 : item.stage === "validation" ? 3 : 1);
    else if (item.action_id) setId(item.action_id);
    else if (item.sku_id) select(item.sku_id);
    else location.assign(item.task_id ? `/tasks/${encodeURIComponent(item.task_id)}` : "/products?tab=matching");
  };
  return (
    <Card title={f.queue} aside={<span>{queueItems.length}</span>}>
      <FilterBar count={Number(stage !== "all") + Number(provider !== "all")} search={<Input label={f.search} value={search} onChange={e => setSearch(e.target.value)}/>}><Select label={f.stage} value={stage} onChange={setStage} options={[{value: "all", label: f.allStages}, ...Object.entries(f.stages).map(([value,label])=>({value,label}))]}/><Select label={f.market} value={provider} onChange={setProvider} options={[{value: "all",label: f.allMarkets}, ...f.markets]}/></FilterBar>
      <QueryState
        pending={query.isPending || (fromAttention && day.isPending)}
        error={query.error || day.error}
        retry={() => { void query.refetch(); if (fromAttention) void day.refetch(); }}
      />
      {query.data && !queueItems.length && (
        <EmptyState title={f.empty} reason={query.data.reason ?? f.noData} />
      )}
      {query.data && <DataTable caption={f.queue} data={items} onOpen={open} columns={[
        {id: "product", header: f.product, cell: ({row: {original: item}}) => <div className="factory-queue-product"><Photo product={{name: item.title, photo_url: products.data?.items.find(p=>p.id===item.sku_id)?.photo_url ?? null}}/><strong title={item.title}>{item.title}</strong></div>},
        {accessorKey: "provider", header: f.queueMarket, cell: ({row}) => row.original.provider ? <MarketplaceTag market={row.original.provider}/> : "—"},
        {accessorKey: "stage", header: f.stage, cell: ({row}) => f.stages[row.original.stage]},
        {accessorKey: "status", header: f.status, cell: ({row}) => <Badge tone={statusTone(row.original.status)}>{statusName(row.original.status)}</Badge>},
        {id: "assignee", header: f.assignee, cell: ({row}) => {const task=tasks.data?.items.find(task=>task.id===row.original.task_id);return task ? task.assignee_name || (task.assignee_id ? f.noData : f.unassigned) : row.original.task_id ? f.noData : f.unassigned;}},
        {id: "open", header: system.actions, cell: ({row}) => <Button onClick={() => open(row.original)}>{!row.original.sku_id && !row.original.action_id ? row.original.task_id ? f.task : f.matchProduct : row.original.action_id && !["photos", "content", "validation"].includes(row.original.stage) ? f.open : system.openFactory}</Button>},
      ]}/>}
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
    </Card>
  );
}
